"""Linux inotify via ctypes + pidfd + timerfd-free deadlines, all in one selectors loop."""
import ctypes, ctypes.util, os, struct, selectors, socket, subprocess, sys, tempfile, time, signal, errno
libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
libc.inotify_init1.argtypes = [ctypes.c_int]
libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
libc.inotify_rm_watch.argtypes = [ctypes.c_int, ctypes.c_int]
IN = dict(ACCESS=0x1, MODIFY=0x2, ATTRIB=0x4, CLOSE_WRITE=0x8, CLOSE_NOWRITE=0x10, OPEN=0x20,
          MOVED_FROM=0x40, MOVED_TO=0x80, CREATE=0x100, DELETE=0x200, DELETE_SELF=0x400,
          MOVE_SELF=0x800, UNMOUNT=0x2000, Q_OVERFLOW=0x4000, IGNORED=0x8000, ISDIR=0x40000000)
IN_NONBLOCK, IN_CLOEXEC = 0o4000, 0o2000000
MASK = (IN["MODIFY"] | IN["ATTRIB"] | IN["CLOSE_WRITE"] | IN["MOVED_FROM"] | IN["MOVED_TO"] |
        IN["CREATE"] | IN["DELETE"] | IN["DELETE_SELF"] | IN["MOVE_SELF"])
names = lambda m: "|".join(k for k, v in IN.items() if m & v)
HDR = struct.Struct("iIII")

class Inotify:
    def __init__(self):
        self.fd = libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if self.fd < 0: raise OSError(ctypes.get_errno(), "inotify_init1")
        self.wd = {}
    def add(self, path, mask=MASK):
        wd = libc.inotify_add_watch(self.fd, os.fsencode(path), mask)
        if wd < 0:
            e = ctypes.get_errno(); raise OSError(e, os.strerror(e), path)
        self.wd[wd] = path; return wd
    def fileno(self): return self.fd
    def read(self):
        out = []
        while True:
            try: buf = os.read(self.fd, 65536)
            except BlockingIOError: return out
            i = 0
            while i < len(buf):
                wd, mask, cookie, ln = HDR.unpack_from(buf, i)
                name = buf[i + 16:i + 16 + ln].rstrip(b"\0").decode("utf-8", "surrogateescape")
                out.append((time.monotonic(), self.wd.get(wd, "?"), name, mask, cookie)); i += 16 + ln

def show(label, ino, root, sel, wait=0.15):
    t = time.monotonic(); evs = []
    end = t + wait
    while time.monotonic() < end:
        for key, _ in sel.select(max(0, end - time.monotonic())):
            if key.fileobj is ino:
                evs += [(round((tt - t) * 1000, 2), os.path.relpath(os.path.join(d, n), root), names(m)) for tt, d, n, m, c in ino.read()]
    return evs

def main():
    print("kernel", os.uname().release, "python", sys.version.split()[0])
    for f in ("max_user_watches", "max_user_instances", "max_queued_events"):
        print(f, open(f"/proc/sys/fs/inotify/{f}").read().strip())
    root = os.path.realpath(tempfile.mkdtemp(prefix="ino-sem-"))
    ino = Inotify(); ino.add(root)
    sel = selectors.DefaultSelector(); sel.register(ino, selectors.EVENT_READ)
    def step(label, fn):
        t = time.monotonic(); fn(); print(f"{label:50s} -> {show(label, ino, root, sel) or 'NOTHING'}")
    log = os.path.join(root, "log.jsonl")
    step("create log.jsonl (open/write/close)", lambda: open(log, "w").write("a\n"))
    fh = open(log, "a", buffering=1)
    step("append via kept-open fd", lambda: fh.write("b\n"))
    step("append via open/append/close", lambda: open(log, "a").write("c\n"))
    def atomic():
        tmp = os.path.join(root, ".s.tmp"); open(tmp, "w").write("{}"); os.replace(tmp, os.path.join(root, "state.json"))
    step("atomic tmp+rename state.json", atomic)
    step("mkdir sub", lambda: os.mkdir(os.path.join(root, "sub")))
    step("create sub/x (sub not watched: non-recursive)", lambda: open(os.path.join(root, "sub", "x"), "w").close())
    ino.add(os.path.join(root, "sub"))
    step("append sub/x after adding watch on sub", lambda: open(os.path.join(root, "sub", "x"), "a").write("x"))
    step("rename sub/x -> moved", lambda: os.rename(os.path.join(root, "sub", "x"), os.path.join(root, "moved")))
    step("unlink moved", lambda: os.unlink(os.path.join(root, "moved")))
    step("chmod log", lambda: os.chmod(log, 0o600))
    # latency: open/append/close and kept-open, 200 trials each
    for kind in ("kept-open", "open/append/close"):
        lat = []
        for i in range(200):
            t = time.monotonic()
            if kind == "kept-open": fh.write("%d\n" % i)
            else: open(log, "a").write("%d\n" % i)
            got = None
            while got is None:
                sel.select(1)
                for tt, d, n, m, c in ino.read():
                    if n == "log.jsonl" and m & IN["MODIFY"] and got is None: got = tt
            lat.append((got - t) * 1000); time.sleep(0.005)
        lat.sort(); print(f"inotify latency {kind}: p50={lat[100]:.3f}ms p99={lat[198]:.3f}ms max={lat[-1]:.3f}ms")
    # overflow: shrink nothing (sysctl needs root); instead flood without reading
    n = int(open("/proc/sys/fs/inotify/max_queued_events").read()) + 1000
    for i in range(n): fh.write("z\n")
    evs = ino.read()
    ov = [e for e in evs if e[3] & IN["Q_OVERFLOW"]]
    print(f"flood of {n} unread appends: {len(evs)} events read back, Q_OVERFLOW events: {len(ov)} (wd={ov[0][1] if ov else None})")
    # identical consecutive events coalesce? (kernel merges identical event with the tail of the queue)
    for i in range(1000): fh.write("y\n")
    print("1000 unread appends to one file ->", len(ino.read()), "events (tail-merge of identical events)")
    # pidfd on a process we did not start (grandchild reparented)
    p = subprocess.run(["/bin/sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
    gpid = int(p.stdout)
    pfd = os.pidfd_open(gpid)
    sel.register(pfd, selectors.EVENT_READ, "pid")
    a, b = socket.socketpair(); sel.register(a, selectors.EVENT_READ, "sock")
    t = time.monotonic(); os.kill(gpid, signal.SIGTERM)
    for key, _ in sel.select(2):
        if key.data == "pid": print(f"pidfd readable {1000*(time.monotonic()-t):.3f}ms after kill of non-child pid {gpid}")
    try:
        p1 = os.pidfd_open(1); print("pidfd_open(1) (root's init): OK", p1)
    except OSError as e: print("pidfd_open(1):", e)
    print("watch cost: adding watches on", end=" ")
    base = tempfile.mkdtemp(prefix="ino-many-")
    for i in range(5000): os.mkdir(os.path.join(base, str(i)))
    t = time.monotonic(); ino2 = Inotify()
    for i in range(5000): ino2.add(os.path.join(base, str(i)))
    print(f"5000 dirs took {1000*(time.monotonic()-t):.1f}ms, one fd")
if __name__ == "__main__": main()
