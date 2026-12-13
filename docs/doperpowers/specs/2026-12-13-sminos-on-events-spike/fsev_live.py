"""Read-only: watch the real trees and summarise what arrives (no writes)."""
import os, sys, time, collections
sys.path.insert(0, os.path.dirname(__file__))
import fsev
H = os.path.expanduser("~")
roots = [os.path.realpath(os.path.join(H, ".claude", d)) for d in ("projects", "sessions", "sminos")]
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 20
lat = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
w = fsev.FSEventsWatcher(roots, latency=lat)
t0 = time.monotonic(); c0 = time.process_time()
time.sleep(dur)
ev = w.events()
cpu = time.process_time() - c0
by = collections.Counter()
ex = {}
for t, p, f, i in ev:
    root = next((r for r in roots if p.startswith(r)), "?")
    k = (os.path.basename(root), os.path.splitext(p)[1] or os.path.basename(p)[:12], fsev.flagnames(f & 0x00FFFF00 & ~0x8000))
    by[k] += 1; ex.setdefault(k, os.path.relpath(p, root))
print(f"{len(ev)} events in {dur}s, {w.batches} callbacks, process CPU {cpu*1000:.0f}ms; drop flags: {sum(1 for _,_,f,_ in ev if f & 7)}")
for k, n in by.most_common(25):
    print(f"{n:6d} {k}  e.g. {ex[k][:80]}")
w.close()
