import os, sys, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fsev
for lat in (0.0, 0.05):
    root = os.path.realpath(tempfile.mkdtemp()); p = os.path.join(root, "one.jsonl"); open(p, "w").close()
    w = fsev.FSEventsWatcher([root], latency=lat); time.sleep(0.5); w.events()
    t = time.monotonic()
    for i in range(200): open(p, "a").write("x\n")
    time.sleep(1.0); ev = w.events()
    print(f"latency={lat}: 200 open/append/close on ONE file in {1000*(time.monotonic()-t-1):.0f}ms -> {len(ev)} events, {w.batches-0} callbacks total")
    w.close()
    root = os.path.realpath(tempfile.mkdtemp())
    w = fsev.FSEventsWatcher([root], latency=lat); time.sleep(0.5); w.events(); b0 = w.batches
    for i in range(2000): open(os.path.join(root, f"f{i}"), "a").write("x\n")
    time.sleep(1.0); ev = w.events()
    print(f"latency={lat}: 2000 new files -> {len(ev)} events ({len({p for _,p,_,_ in ev})} distinct paths) in {w.batches-b0} callbacks; drop flags {sum(1 for _,_,f,_ in ev if f&7)}")
    w.close()
