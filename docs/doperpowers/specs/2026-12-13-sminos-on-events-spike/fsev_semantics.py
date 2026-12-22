"""What FSEvents reports for each operation the daemon cares about, and when."""
import os, sys, tempfile, time, json
sys.path.insert(0, os.path.dirname(__file__))
import fsev

latency = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
root = os.path.realpath(tempfile.mkdtemp(prefix="fsev-sem-"))
w = fsev.FSEventsWatcher([root], latency=latency)
time.sleep(0.3)
T0 = time.monotonic()
marks = []

def mark(label):
    marks.append((time.monotonic() - T0, label))

def drain(wait=0.4):
    time.sleep(wait)
    for t, p, f, i in w.events():
        print(f"  +{(t - T0) * 1000:8.1f}ms  {os.path.relpath(p, root):24s} {fsev.flagnames(f)}")

def step(label, fn, wait=0.4):
    print(f"[{(time.monotonic() - T0) * 1000:8.1f}ms] {label}")
    fn()
    drain(wait)

log = os.path.join(root, "log.jsonl")
step("create+first write log.jsonl", lambda: open(log, "a").write('{"a":1}\n'))
fh = open(log, "a", buffering=1)
step("append 1 line (kept-open fd)", lambda: fh.write('{"a":2}\n'))
step("append 1 line again", lambda: fh.write('{"a":3}\n'))
def burst():
    for k in range(1000):
        fh.write(json.dumps({"k": k}) + "\n")
step("burst 1000 appends", burst)
def atomic():
    tmp = os.path.join(root, ".state.json.tmp")
    with open(tmp, "w") as f:
        f.write("{}")
    os.replace(tmp, os.path.join(root, "state.json"))
step("atomic write state.json (tmp + rename)", atomic)
step("atomic write state.json again (replaces existing)", atomic)
step("mkdir sub/", lambda: os.mkdir(os.path.join(root, "sub")))
step("create sub/deep.jsonl", lambda: open(os.path.join(root, "sub", "deep.jsonl"), "w").write("x\n"))
step("rename sub/deep.jsonl -> sub/moved.jsonl", lambda: os.rename(os.path.join(root, "sub", "deep.jsonl"), os.path.join(root, "sub", "moved.jsonl")))
step("unlink sub/moved.jsonl", lambda: os.unlink(os.path.join(root, "sub", "moved.jsonl")))
step("touch (utime) log.jsonl", lambda: os.utime(log))
step("chmod log.jsonl", lambda: os.chmod(log, 0o600))
def lock():
    fd = os.open(os.path.join(root, "x.lock"), os.O_CREAT | os.O_RDWR)
    import fcntl
    fcntl.flock(fd, fcntl.LOCK_EX); fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)
step("open O_CREAT + flock x.lock", lock)
def create_delete_fast():
    p = os.path.join(root, "ephemeral")
    open(p, "w").close(); os.unlink(p)
step("create then delete immediately", create_delete_fast)
def append_after_create_delay():
    p = os.path.join(root, "late.jsonl")
    open(p, "w").close()
    time.sleep(1.0)
    open(p, "a").write("y\n")
step("create late.jsonl, wait 1s, append (do stale Created bits stick?)", append_after_create_delay, 0.5)
step("append late.jsonl again after 0.5s", lambda: open(os.path.join(root, "late.jsonl"), "a").write("z\n"))
fh.close()
step("rm -r sub/", lambda: os.rmdir(os.path.join(root, "sub")))
print("callback threads:", w.callback_thread_ids, "batches:", w.batches)
w.close()
import shutil; shutil.rmtree(root)
