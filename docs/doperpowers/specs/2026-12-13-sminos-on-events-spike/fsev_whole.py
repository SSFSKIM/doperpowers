"""Read-only: what is the whole machine's FSEvents traffic right now? Counts by path prefix."""
import os, sys, time, collections
sys.path.insert(0, os.path.dirname(__file__))
import fsev
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 10
depth = int(sys.argv[2]) if len(sys.argv) > 2 else 4
w = fsev.FSEventsWatcher(["/"], latency=0.05)
c0 = time.process_time(); time.sleep(dur); ev = w.events(); cpu = time.process_time() - c0
by = collections.Counter("/".join(p.split("/")[:depth + 1]) for _, p, f, _ in ev)
print(f"{len(ev)} events/{dur}s ({len(ev)/dur:.0f}/s), {w.batches} callbacks, our CPU {cpu*1000:.0f}ms, drop-flagged {sum(1 for _,_,f,_ in ev if f & 7)}")
for k, n in by.most_common(15): print(f"{n:8d} {k}")
w.close()
