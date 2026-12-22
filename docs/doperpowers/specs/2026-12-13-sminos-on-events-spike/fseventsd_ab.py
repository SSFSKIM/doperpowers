"""fseventsd CPU seconds per 30s window, alternating without / with our FileEvents stream on ~/.claude/{projects,sessions,sminos}."""
import os, sys, time, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fsev
pid = os.popen("pgrep -x fseventsd").read().strip()
def cpu():
    t = os.popen(f"ps -o time= -p {pid}").read().strip()   # M:SS.ss
    m, s = t.split(":"); return int(m) * 60 + float(s)
roots = [os.path.realpath(os.path.expanduser(f"~/.claude/{d}")) for d in ("projects", "sessions", "sminos")]
for rnd in range(3):
    for withs in (False, True):
        w = fsev.FSEventsWatcher(roots, latency=0.0) if withs else None
        c0 = cpu(); time.sleep(30); c1 = cpu()
        n = len(w.events()) if w else 0
        if w: w.close()
        print(f"round {rnd} {'WITH stream   ' if withs else 'without stream'}: fseventsd {c1-c0:.2f} CPU-s / 30s ({(c1-c0)/30*100:.1f}%)" + (f", stream got {n} events" if withs else ""), flush=True)
