"""Does FSEvents report an append made through an fd that stays open? (vs open/append/close)"""
import os, sys, tempfile, time, fcntl
sys.path.insert(0, os.path.dirname(__file__))
import fsev
root = os.path.realpath(tempfile.mkdtemp(prefix="fsev-fd-"))
p = os.path.join(root, "w.jsonl")
fd = os.open(p, os.O_CREAT | os.O_WRONLY | os.O_APPEND)
time.sleep(0.5)
w = fsev.FSEventsWatcher([root], latency=0.0)
time.sleep(0.5); w.events()
T0 = time.monotonic()
def show(label, wait=1.0):
    time.sleep(wait)
    ev = w.events()
    print(f"{label:55s} -> {[(round((t-T0)*1000), os.path.basename(x), fsev.flagnames(f)) for t,x,f,i in ev] or 'NO EVENT'}")
os.write(fd, b'{"a":1}\n'); show("os.write on open O_APPEND fd")
os.write(fd, b'{"a":2}\n'*5000); show("os.write 5000 lines on open fd")
os.fsync(fd); show("fsync open fd")
fcntl.fcntl(fd, fcntl.F_FULLFSYNC); show("F_FULLFSYNC open fd")
fd2 = os.open(p, os.O_RDONLY); os.close(fd2); show("open+close RDONLY another fd")
fd3 = os.open(p, os.O_WRONLY|os.O_APPEND); os.close(fd3); show("open+close WRONLY (no write)")
os.close(fd); show("close the writing fd")
with open(p, "ab") as f: f.write(b"x\n")
show("open/append/close")
for k in range(5):
    with open(p, "ab") as f: f.write(b"x\n")
    time.sleep(0.05)
show("5x open/append/close 50ms apart")
w.close()
