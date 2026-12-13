"""Cost of watching N existing files with kqueue (one O_EVTONLY fd each). Read-only on the real tree."""
import os, sys, select, time, resource, subprocess
N = int(sys.argv[1])
root = os.path.expanduser("~/.claude/projects")
paths = []
for d, _, fs in os.walk(root):
    paths += [os.path.join(d, f) for f in fs]
    if len(paths) >= N: break
paths = [p for p in paths if os.path.isfile(p)][:N]
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
r0 = rss(); kq = select.kqueue(); t = time.monotonic(); fds = []
for p in paths:
    try: fd = os.open(p, os.O_EVTONLY)
    except OSError: continue
    fds.append(fd)
    kq.control([select.kevent(fd, select.KQ_FILTER_VNODE, select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME)], 0)
dt = time.monotonic() - t
c0 = time.process_time(); evs = kq.control(None, 1000, 10); idle = time.process_time() - c0
print(f"N={N}: open+register {dt*1000:.0f}ms ({dt/N*1e6:.1f}us/file), RSS +{rss()-r0:.1f}MB, "
      f"events in 10s: {len(evs)}, CPU in 10s wait: {idle*1000:.1f}ms")
