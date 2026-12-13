"""Idle cost, memory, GIL contention, close-while-busy and exit-without-close of the ctypes FSEvents watcher."""
import os, sys, time, tempfile, threading, resource, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
mode = sys.argv[1]
if mode == "idle":
    r0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    import fsev
    r1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    root = os.path.realpath(tempfile.mkdtemp())
    w = fsev.FSEventsWatcher([root, os.path.expanduser("~/.claude/sminos")], latency=0.0)
    r2 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    c0 = time.process_time(); time.sleep(30); c = time.process_time() - c0
    print(f"import ctypes+frameworks: +{(r1-r0)/2**20:.1f}MB maxrss; stream: +{(r2-r1)/2**20:.1f}MB; "
          f"30s with a stream (incl. ~/.claude/sminos live traffic, {len(w.events())} events): CPU {c*1000:.1f}ms; threads now {threading.active_count()} py-visible")
    w.close()
elif mode == "gil":
    import fsev
    root = os.path.realpath(tempfile.mkdtemp())
    got = {}
    w = fsev.FSEventsWatcher([root], latency=0.0, on_batch=lambda b: [got.setdefault(p, t) for t, p, f, i in b])
    stop = False
    def spin():
        x = 0
        while not stop: x += 1   # pure-Python CPU loop holding the GIL in 5ms slices
    th = threading.Thread(target=spin); th.start()
    lat = []
    for i in range(60):
        p = os.path.join(root, f"g{i}"); t = time.monotonic(); open(p, "w").write("x"); 
        while p not in got and time.monotonic() - t < 3: time.sleep(0.001)
        lat.append((got.get(p, t + 3) - t) * 1000); time.sleep(0.03)
    stop = True; th.join(); lat.sort()
    print(f"callback latency with a GIL-holding busy thread: p50={lat[30]:.1f}ms p90={lat[54]:.1f}ms max={lat[-1]:.1f}ms (switch interval {sys.getswitchinterval()*1000:.0f}ms)")
    w.close()
elif mode == "closebusy":
    import fsev
    root = os.path.realpath(tempfile.mkdtemp())
    stop = False
    def churn():
        i = 0
        while not stop:
            open(os.path.join(root, f"c{i%50}"), "a").write("x"); i += 1
            time.sleep(0.0005)
    th = threading.Thread(target=churn); th.start()
    for k in range(40):
        w = fsev.FSEventsWatcher([root], latency=0.0); time.sleep(0.02); w.events(); w.close()
    stop = True; th.join(); print("40 create/close cycles under churn: OK")
elif mode == "exitopen":
    import fsev
    root = os.path.realpath(tempfile.mkdtemp())
    w = fsev.FSEventsWatcher([root], latency=0.0, on_batch=lambda b: time.sleep(0.01))
    def churn():
        i = 0
        while True:
            open(os.path.join(root, f"c{i%50}"), "a").write("x"); i += 1
    threading.Thread(target=churn, daemon=True).start()
    time.sleep(0.3)
    sys.exit(0)   # interpreter finalizes while the dispatch thread may be inside the callback
