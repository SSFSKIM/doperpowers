"""kqueue EVFILT_VNODE / PROC / TIMER / sockets on macOS: what is reported, and when."""
import os, sys, select, socket, tempfile, time, subprocess, signal
K = select
NOTES = {K.KQ_NOTE_DELETE: "DELETE", K.KQ_NOTE_WRITE: "WRITE", K.KQ_NOTE_EXTEND: "EXTEND",
         K.KQ_NOTE_ATTRIB: "ATTRIB", K.KQ_NOTE_LINK: "LINK", K.KQ_NOTE_RENAME: "RENAME",
         K.KQ_NOTE_REVOKE: "REVOKE"}
ALL = sum(NOTES)
O_EVTONLY = getattr(os, "O_EVTONLY", 0x8000)
names = lambda f: "|".join(n for b, n in NOTES.items() if f & b)
root = os.path.realpath(tempfile.mkdtemp(prefix="kq-sem-"))
kq = K.kqueue()
ident = {}
def watch(path):
    fd = os.open(path, O_EVTONLY)
    kq.control([K.kevent(fd, K.KQ_FILTER_VNODE, K.KQ_EV_ADD | K.KQ_EV_CLEAR, ALL)], 0)
    ident[fd] = os.path.relpath(path, root); return fd
T0 = time.monotonic()
def step(label, fn, wait=0.2):
    t = time.monotonic(); fn()
    evs = []
    end = time.monotonic() + wait
    while (r := kq.control(None, 64, max(0, end - time.monotonic()))):
        now = time.monotonic()
        evs += [(round((now - t) * 1000, 2), ident.get(e.ident, e.ident), names(e.fflags)) for e in r]
    print(f"{label:52s} -> {evs or 'NOTHING'}")
log = os.path.join(root, "log.jsonl"); open(log, "w").close()
watch(root); watch(log)
fh = open(log, "a", buffering=1)
step("append via kept-open fd", lambda: fh.write("a\n"))
step("append via open/append/close", lambda: open(log, "a").write("b\n"))
step("create new file new.jsonl in dir", lambda: open(os.path.join(root, "new.jsonl"), "w").close())
watch(os.path.join(root, "new.jsonl"))
step("mkdir sub", lambda: os.mkdir(os.path.join(root, "sub")))
watch(os.path.join(root, "sub"))
step("create sub/x (nested: root dir fd sees it?)", lambda: open(os.path.join(root, "sub", "x"), "w").close())
step("append to sub/x (unwatched file)", lambda: open(os.path.join(root, "sub", "x"), "a").write("x"))
step("rename new.jsonl -> renamed.jsonl", lambda: os.rename(os.path.join(root, "new.jsonl"), os.path.join(root, "renamed.jsonl")))
def atomic():
    tmp = os.path.join(root, ".s.tmp"); open(tmp, "w").write("{}"); os.replace(tmp, log)
step("atomic replace onto log.jsonl (watched)", atomic)
step("unlink renamed.jsonl", lambda: os.unlink(os.path.join(root, "renamed.jsonl")))
step("truncate log fd's old inode? (write to replaced fh)", lambda: fh.write("c\n"))
step("chmod root", lambda: os.chmod(root, 0o755))
# ---- PROC: a pid that is not our child (double fork through sh), and pids of other users
p = subprocess.run(["/bin/sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
gpid = int(p.stdout)
print("grandchild pid", gpid, "parent:", subprocess.run(["ps", "-o", "ppid=", "-p", str(gpid)], capture_output=True, text=True).stdout.strip())
kq.control([K.kevent(gpid, K.KQ_FILTER_PROC, K.KQ_EV_ADD | K.KQ_EV_ONESHOT, K.KQ_NOTE_EXIT)], 0)
for pid, who in [(1, "launchd (root)"), (int(subprocess.run(["pgrep", "-x", "fseventsd"], capture_output=True, text=True).stdout), "fseventsd (root)"),
                 (int(subprocess.run(["pgrep", "-x", "WindowServer"], capture_output=True, text=True).stdout or 0), "WindowServer (_windowserver)")]:
    try:
        kq2 = K.kqueue(); kq2.control([K.kevent(pid, K.KQ_FILTER_PROC, K.KQ_EV_ADD, K.KQ_NOTE_EXIT)], 0)
        print(f"EVFILT_PROC register on pid {pid} {who}: OK"); kq2.close()
    except OSError as e:
        print(f"EVFILT_PROC register on pid {pid} {who}: {e}")
try:
    kq.control([K.kevent(999999, K.KQ_FILTER_PROC, K.KQ_EV_ADD, K.KQ_NOTE_EXIT)], 0)
except OSError as e:
    print("EVFILT_PROC on nonexistent pid:", e)
# ---- one kqueue for timer + socket + proc
a, b = socket.socketpair()
kq.control([K.kevent(a.fileno(), K.KQ_FILTER_READ, K.KQ_EV_ADD),
            K.kevent(1, K.KQ_FILTER_TIMER, K.KQ_EV_ADD | K.KQ_EV_ONESHOT, 0, 150)], 0)  # 150 ms (default unit ms)
t = time.monotonic()
os.kill(gpid, signal.SIGTERM); tk = time.monotonic()
seen = {}
def later():
    time.sleep(0.07); b.send(b"hi")
import threading; threading.Thread(target=later).start()
while len(seen) < 3:
    for e in kq.control(None, 8, 2):
        now = time.monotonic()
        key = {K.KQ_FILTER_PROC: "proc-exit", K.KQ_FILTER_TIMER: "timer150ms", K.KQ_FILTER_READ: "socket"}.get(e.filter, e.filter)
        if key in ("proc-exit", "timer150ms", "socket"):
            seen[key] = (round((now - t) * 1000, 2), e.data)
print("same-kqueue wakeups (ms since kill; data):", seen)
