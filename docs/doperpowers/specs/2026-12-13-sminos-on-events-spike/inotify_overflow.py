import os, sys, tempfile, time, subprocess
sys.path.insert(0, "/spike")
from inotify_spike import Inotify, IN, names
root = tempfile.mkdtemp(prefix="ino-ov-"); ino = Inotify(); ino.add(root)
n = int(open("/proc/sys/fs/inotify/max_queued_events").read())
for i in range(n + 500): open(os.path.join(root, f"f{i}"), "w").close()   # CREATE+CLOSE_WRITE per file: distinct events
evs = ino.read()
ov = [e for e in evs if e[3] & IN["Q_OVERFLOW"]]
print(f"{n+500} distinct creates unread: read {len(evs)} events; Q_OVERFLOW={len(ov)} at index {evs.index(ov[0]) if ov else None}, wd of overflow event={ov[0][1] if ov else None}")
print("uid", os.getuid(), end="; ")
try: fd = os.pidfd_open(1); print("pidfd_open(1) as non-root: OK")
except OSError as e: print("pidfd_open(1) as non-root:", e)
