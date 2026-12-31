"""sminos_waiter — one kernel queue for a process's hints and deadlines (E2
of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

A Waiter is owned by one thread, the only one that calls anything here
but `wake` and the `inject_*` hooks, which any thread may call. It holds:

- directory watches (`watch_dir`) and, where the platform needs them, file
  watches (`watch_file`: on macOS a directory's descriptor never reports a
  write to a file inside it, so a file whose appends matter has its own;
  on Linux a directory watch reports its files' writes by name, and
  `watch_file` is a no-op);
- a watch on one file of its own (`watch_own_file`), on both platforms: for
  a process that watches no directory (a bridge child watching its own
  session record while a dialog is drawn, E4); with `lazy_inotify` a Linux
  waiter holds no inotify instance until such a watch is asked for and
  closes it when the last one goes (128 instances a user by default, so a
  process per session must not hold one at idle);
- process exits (`watch_pid`), for pids this process did not start;
- readable descriptors (`add_reader`: sockets);
- deadlines (`call_at`, `cancel`), a heap that sets the wait's timeout.

macOS: one kqueue (EVFILT_VNODE on O_EVTONLY descriptors, EVFILT_PROC with
NOTE_EXIT, EVFILT_READ). Linux: one epoll holding one inotify descriptor
(ctypes), a pidfd per watched process and the readers. Python's standard
library and ctypes only (N3).

`wait(timeout)` returns hints, never facts (N2):

  ("dir", path, name|None)   entries of the watched directory `path` changed:
                             `name` the entry on Linux, None on macOS (list it)
  ("file", path, "write")    a watched file (macOS), or a file of a watched
                             directory (Linux), was written: stat it
  ("gone", path, None)       the watched directory or file itself was deleted,
                             renamed or revoked: its watch is dropped, and the
                             path, if it is there again, is another file
  ("pid", pid, None)         a watched process exited (its watch is dropped)
  ("timer", token, None)     a deadline fell due
  ("read", token, None)      a reader's descriptor is readable
  ("overflow", None, None)   hints were lost: whatever is tracked is re-read

A consumer re-reads what a hint names and never counts hints: the kernel
merges identical ones. Registration failures are OSError as the kernel
gives them (EMFILE or ENFILE: descriptors; ENOSPC: inotify's watch limit;
ENOENT, EACCES), for the consumer to take as degraded coverage.

The `inject_*` hooks stand for what tests and the fleet bench cannot make
happen on demand: an overflow, and a stretch in which the kernel's file
hints are lost without one (what a dead watch looks like from here).
"""

import ctypes
import errno
import heapq
import itertools
import os
import select
import signal
import struct
import sys
import threading
import time

LINUX = sys.platform.startswith("linux")
DARWIN = sys.platform == "darwin"
KIND = "inotify" if LINUX else "kqueue"
# One wait returns at most this many kernel events; more are there at the next.
BATCH = 512


_SYSCTL = []   # macOS: [ctypes sysctl] once loaded


def process_state(pid):
    """"gone", "zombie" (exited, not yet reaped by its parent: kill(0) still
    succeeds on it), "running", or None when this cannot tell. Read now:
    macOS's kinfo_proc (p_stat at byte 36, beside the p_pid at 40 that
    sminos._darwin_start reads), Linux's /proc/<pid>/stat."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if LINUX:
        try:
            with open("/proc/%d/stat" % pid) as f:
                state = f.read().rsplit(")", 1)[1].split()[0]
        except FileNotFoundError:
            return "gone"
        except (OSError, IndexError):
            return None
        return "zombie" if state in ("Z", "X", "x") else "running"
    if not DARWIN:
        return None
    if not _SYSCTL:
        fn = ctypes.CDLL(None, use_errno=True).sysctl
        fn.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                       ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
        fn.restype = ctypes.c_int
        _SYSCTL.append(fn)
    size = 648   # sizeof(struct kinfo_proc), 64-bit
    mib = (ctypes.c_int * 4)(1, 14, 1, pid)   # CTL_KERN, KERN_PROC, KERN_PROC_PID
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(size)
    if _SYSCTL[0](mib, 4, buf, ctypes.byref(n), None, 0) != 0:
        return None
    if n.value == 0:
        return "gone"
    if n.value != size or struct.unpack_from("=i", buf, 40)[0] != pid:
        return None
    return "zombie" if buf.raw[36] == 5 else "running"   # SZOMB


class _Base:
    """The deadline heap, the wake pipe and the injection hooks both platforms share."""

    def __init__(self):
        self._timers = []          # (when, n, token)
        self._due_at = {}          # token → when, the one deadline it has
        self._seq = itertools.count()
        self._injected = []        # hints handed in by another thread (inject_overflow)
        self._deaf_until = 0.0     # monotonic: file hints dropped before this (inject_deaf)
        self._lock = threading.Lock()
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_r, False)
        os.set_blocking(self._wake_w, False)
        self._signals = None       # the wakeup descriptor before this one's (wake_on_signals)

    # ------------------------------------------------ deadlines

    def call_at(self, when, token):
        """`token` falls due at monotonic `when`; a token has one deadline,
        the earlier of two kept."""
        held = self._due_at.get(token)
        if held is not None and held <= when:
            return
        self._due_at[token] = when
        heapq.heappush(self._timers, (when, next(self._seq), token))

    def cancel(self, token):
        self._due_at.pop(token, None)

    def due(self, token):
        """When `token` falls due, or None."""
        return self._due_at.get(token)

    def _timeout(self, cap):
        while self._timers and self._due_at.get(self._timers[0][2]) != self._timers[0][0]:
            heapq.heappop(self._timers)   # cancelled, or moved earlier
        if not self._timers:
            return cap
        t = max(0.0, self._timers[0][0] - time.monotonic())
        return t if cap is None else min(t, cap)

    def _fired(self):
        now, out = time.monotonic(), []
        while self._timers and self._timers[0][0] <= now:
            when, _, token = heapq.heappop(self._timers)
            if self._due_at.get(token) == when:
                del self._due_at[token]
                out.append(("timer", token, None))
        return out

    # ------------------------------------------------ other threads

    def wake(self):
        """Ends a wait in progress (any thread)."""
        try:
            os.write(self._wake_w, b"x")
        except (BlockingIOError, OSError):
            pass

    def wake_on_signals(self):
        """A signal ends a wait in progress, so its handler runs at once (the
        main thread's waiter alone). Without it, one that arrives after Python
        last looked and before the kernel sleeps, or that another thread takes,
        only leaves a mark: its handler runs when something else ends the wait."""
        self._signals = signal.set_wakeup_fd(self._wake_w, warn_on_full_buffer=False)

    def inject_overflow(self):
        """Hints were lost, as the kernel says it (any thread): the next wait
        returns an overflow."""
        with self._lock:
            self._injected.append(("overflow", None, None))
        self.wake()

    def inject_deaf(self, seconds):
        """The kernel's directory and file hints are dropped for `seconds`,
        with no overflow said (any thread): a watch that died silently."""
        self._deaf_until = time.monotonic() + seconds

    def _drain_wake(self):
        try:
            while os.read(self._wake_r, 4096):
                pass
        except (BlockingIOError, OSError):
            pass
        with self._lock:
            out, self._injected = self._injected, []
        return out

    def _heard(self, hints):
        if self._deaf_until and time.monotonic() < self._deaf_until:
            return [h for h in hints if h[0] not in ("dir", "file", "gone")]
        return hints

    def _close_wake(self):
        if self._signals is not None:
            signal.set_wakeup_fd(self._signals)
            self._signals = None
        for fd in (self._wake_r, self._wake_w):
            try:
                os.close(fd)
            except OSError:
                pass


if not LINUX:
    O_EVTONLY = getattr(os, "O_EVTONLY", 0x8000)
    _VN = (select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME
           | select.KQ_NOTE_REVOKE | select.KQ_NOTE_ATTRIB | select.KQ_NOTE_LINK)
    _GONE = select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME | select.KQ_NOTE_REVOKE

    class Waiter(_Base):
        kind = KIND
        files_need_watch = True

        def __init__(self, lazy_inotify=False):
            super().__init__()
            self.kq = None
            try:
                self.kq = select.kqueue()
                self._fd = {}        # fd → (kind, path)
                self._path = {}      # path → fd
                self._pids = set()
                self._readers = {}   # fd → token
                self._read([self._wake_r], "wake")
            except BaseException:
                # Refused part way (a descriptor limit): nothing it opened is left behind, since a blind
                # projection asks for a waiter again after every pass (Projection._try_kernel).
                if self.kq is not None:
                    self.kq.close()
                self._close_wake()
                raise

        def _read(self, fds, token):
            for fd in fds:
                self._readers[fd] = token
                self.kq.control([select.kevent(fd, select.KQ_FILTER_READ, select.KQ_EV_ADD)], 0)

        def _vnode(self, path, kind):
            if path in self._path:
                return
            fd = os.open(path, O_EVTONLY | os.O_CLOEXEC)
            try:
                self.kq.control([select.kevent(fd, select.KQ_FILTER_VNODE, select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                                               _VN)], 0)
            except OSError:
                os.close(fd)
                raise
            self._fd[fd] = (kind, path)
            self._path[path] = fd

        def watch_dir(self, path):
            self._vnode(path, "dir")

        def watch_file(self, path):
            self._vnode(path, "file")

        def watch_own_file(self, path):
            """A file watched for its own writes and its replacement (a kqueue descriptor: no scarce instance)."""
            self._vnode(path, "file")

        def watching(self, path):
            return path in self._path

        def unwatch(self, path):
            fd = self._path.pop(path, None)
            if fd is not None:
                del self._fd[fd]
                os.close(fd)   # its knote goes with it

        def watch_pid(self, pid):
            """Whether the exit of `pid` is watched now: False when it is gone already."""
            try:
                self.kq.control([select.kevent(int(pid), select.KQ_FILTER_PROC,
                                               select.KQ_EV_ADD | select.KQ_EV_ONESHOT, select.KQ_NOTE_EXIT)], 0)
            except ProcessLookupError:
                return False
            self._pids.add(int(pid))
            return True

        def unwatch_pid(self, pid):
            if int(pid) in self._pids:
                self._pids.discard(int(pid))
                try:
                    self.kq.control([select.kevent(int(pid), select.KQ_FILTER_PROC, select.KQ_EV_DELETE)], 0)
                except OSError:
                    pass

        def add_reader(self, fd, token):
            self._read([fd if isinstance(fd, int) else fd.fileno()], token)

        def remove_reader(self, fd):
            fd = fd if isinstance(fd, int) else fd.fileno()
            if self._readers.pop(fd, None) is not None:
                try:
                    self.kq.control([select.kevent(fd, select.KQ_FILTER_READ, select.KQ_EV_DELETE)], 0)
                except OSError:
                    pass

        def pids(self):
            return set(self._pids)

        def watching_pid(self, pid):
            return pid in self._pids

        def counts(self):
            dirs = sum(1 for k, _ in self._fd.values() if k == "dir")
            return {"dirs": dirs, "files": len(self._fd) - dirs, "pids": len(self._pids)}

        def watches(self):
            """The descriptors the watches hold (counts' dirs and files), without walking them: asked before
            every new watch."""
            return len(self._fd)

        def wait(self, timeout=None):
            out = []
            try:
                events = self.kq.control(None, BATCH, self._timeout(timeout))
            except InterruptedError:
                events = []
            for e in events:
                if e.filter == select.KQ_FILTER_PROC:
                    if e.ident in self._pids:
                        self._pids.discard(e.ident)
                        out.append(("pid", e.ident, None))
                elif e.filter == select.KQ_FILTER_READ:
                    token = self._readers.get(e.ident)
                    if token == "wake":
                        out += self._drain_wake()
                    elif token is not None:
                        out.append(("read", token, None))
                elif e.filter == select.KQ_FILTER_VNODE and e.ident in self._fd:
                    kind, path = self._fd[e.ident]
                    gone = e.fflags & _GONE
                    if kind == "dir":
                        if gone:
                            self.unwatch(path)
                            out.append(("gone", path, None))
                        else:
                            out.append(("dir", path, None))
                    else:
                        if e.fflags & (select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_ATTRIB):
                            out.append(("file", path, "write"))
                        if gone:
                            self.unwatch(path)
                            out.append(("gone", path, None))
            return self._heard(out) + self._fired()

        def close(self):
            for path in list(self._path):
                self.unwatch(path)
            self.kq.close()
            self._close_wake()

        def limits(self):
            return {}

else:
    import selectors

    def _load_libc():
        """The process's own libc, found without `find_library`, which runs `ldconfig` at import: a bridge child
        imports this at every session's start, and a process that refuses children must import it too."""
        for name in (None, "libc.so.6"):
            try:
                lib = ctypes.CDLL(name, use_errno=True)
                lib.inotify_init1
                return lib
            except (OSError, AttributeError):
                pass
        from ctypes import util as ctypes_util   # not `import ctypes.util`: that makes `ctypes` this function's local
        return ctypes.CDLL(ctypes_util.find_library("c") or "libc.so.6", use_errno=True)

    _libc = _load_libc()
    _libc.inotify_init1.argtypes = [ctypes.c_int]
    _libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
    _libc.inotify_rm_watch.argtypes = [ctypes.c_int, ctypes.c_int]
    IN_MODIFY, IN_ATTRIB, IN_CLOSE_WRITE, IN_MOVED_FROM, IN_MOVED_TO = 0x2, 0x4, 0x8, 0x40, 0x80
    IN_CREATE, IN_DELETE, IN_DELETE_SELF, IN_MOVE_SELF = 0x100, 0x200, 0x400, 0x800
    IN_Q_OVERFLOW, IN_IGNORED, IN_ONLYDIR, IN_ISDIR = 0x4000, 0x8000, 0x01000000, 0x40000000
    IN_NONBLOCK, IN_CLOEXEC = 0o4000, 0o2000000
    # A directory's watch reports its files' writes by name (IN_MODIFY), so a
    # file needs no watch of its own.
    # IN_ATTRIB: a touch (daemon/nudge) closes the file before it moves its time, and only the second says it moved.
    _DIRMASK = (IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE
                | IN_DELETE_SELF | IN_MOVE_SELF | IN_ONLYDIR)
    _HDR = struct.Struct("iIII")
    # A file watched alone (watch_own_file): its writes, its link count (a rename over it), itself gone.
    _FILEMASK = IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB | IN_DELETE_SELF | IN_MOVE_SELF

    def _proc_int(name):
        try:
            with open("/proc/sys/fs/inotify/" + name) as f:
                return int(f.read())
        except (OSError, ValueError):
            return None

    class Waiter(_Base):
        kind = KIND
        files_need_watch = False

        def __init__(self, lazy_inotify=False):
            super().__init__()
            self.sel = None
            self.ifd, self.init_error = -1, None
            try:
                self.sel = selectors.DefaultSelector()
                self.lazy = lazy_inotify
                if not lazy_inotify:
                    self._inotify_init()
                self.sel.register(self._wake_r, selectors.EVENT_READ, ("wake", None))
            except BaseException:
                # Refused part way (a descriptor limit): nothing it opened is left behind, since a blind
                # projection asks for a waiter again after every pass (Projection._try_kernel).
                if self.ifd >= 0:
                    os.close(self.ifd)
                if self.sel is not None:
                    self.sel.close()
                self._close_wake()
                raise
            self._wd = {}      # wd → path
            self._path = {}    # path → wd
            self._own = set()  # paths watched as files of their own (watch_own_file)
            self._pidfd = {}   # pid → pidfd

        def _inotify_init(self):
            """The inotify instance. None to be had (max_user_instances reached): watches fail as EMFILE, and
            pids, readers and deadlines still work."""
            self.ifd = _libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
            self.init_error = None if self.ifd >= 0 else ctypes.get_errno()
            if self.ifd >= 0:
                self.sel.register(self.ifd, selectors.EVENT_READ, ("inotify", None))

        def _ensure_inotify(self, path):
            if self.ifd < 0 and self.lazy:
                self._inotify_init()
            if self.ifd < 0:
                raise OSError(self.init_error or errno.EMFILE, "no inotify instance: %s"
                              % os.strerror(self.init_error or errno.EMFILE), path)

        def _release_inotify(self):
            """A lazy waiter's instance closed once it holds no watch."""
            if self.lazy and self.ifd >= 0 and not self._wd:
                try:
                    self.sel.unregister(self.ifd)
                except (KeyError, ValueError):
                    pass
                os.close(self.ifd)
                self.ifd = -1

        def watch_dir(self, path):
            self._add(path, _DIRMASK)

        def watch_own_file(self, path):
            """One file watched for its own writes and its replacement (an inotify watch on the file itself)."""
            self._add(path, _FILEMASK)
            self._own.add(path)

        def _add(self, path, mask):
            if path in self._path:
                return
            self._ensure_inotify(path)
            wd = _libc.inotify_add_watch(self.ifd, os.fsencode(path), mask)
            if wd < 0:
                e = ctypes.get_errno()
                self._release_inotify()
                raise OSError(e, os.strerror(e), path)
            old = self._wd.get(wd)
            if old is not None and old != path:
                self._path.pop(old, None)   # the same inode reached by another path
            self._wd[wd] = path
            self._path[path] = wd

        def watch_file(self, path):
            """A file of a watched directory is reported by that directory's watch."""

        def watching(self, path):
            return path in self._path

        def unwatch(self, path):
            wd = self._path.pop(path, None)
            self._own.discard(path)
            if wd is not None:
                self._wd.pop(wd, None)
                _libc.inotify_rm_watch(self.ifd, wd)
                self._release_inotify()

        def watch_pid(self, pid):
            pid = int(pid)
            if pid in self._pidfd:
                return True
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                return False
            try:
                self.sel.register(fd, selectors.EVENT_READ, ("pid", pid))
            except BaseException:
                os.close(fd)   # published only once registered
                raise
            self._pidfd[pid] = fd
            return True

        def unwatch_pid(self, pid):
            fd = self._pidfd.pop(int(pid), None)
            if fd is not None:
                try:
                    self.sel.unregister(fd)
                except (KeyError, ValueError):
                    pass
                os.close(fd)

        def add_reader(self, fd, token):
            self.sel.register(fd, selectors.EVENT_READ, ("read", token))

        def remove_reader(self, fd):
            try:
                self.sel.unregister(fd)
            except (KeyError, ValueError):
                pass

        def pids(self):
            return set(self._pidfd)

        def watching_pid(self, pid):
            return pid in self._pidfd

        def counts(self):
            return {"dirs": len(self._path) - len(self._own), "files": len(self._own), "pids": len(self._pidfd),
                    "instances": 1 if self.ifd >= 0 else 0}

        def watches(self):
            return len(self._path)

        def limits(self):
            return {"inotifyWatches": _proc_int("max_user_watches"),
                    "inotifyInstances": _proc_int("max_user_instances")}

        def _inotify(self):
            out = []
            while True:
                if self.ifd < 0:
                    return out   # a lazy instance released by its last watch's end, in the buffer just read
                try:
                    buf = os.read(self.ifd, 65536)
                except BlockingIOError:
                    return out
                i = 0
                while i < len(buf):
                    wd, mask, _cookie, ln = _HDR.unpack_from(buf, i)
                    name = buf[i + 16:i + 16 + ln].rstrip(b"\0").decode("utf-8", "surrogateescape") or None
                    i += 16 + ln
                    if mask & IN_Q_OVERFLOW:
                        out.append(("overflow", None, None))
                        continue
                    path = self._wd.get(wd)
                    if path is None:
                        continue
                    if mask & IN_IGNORED:
                        # The watch is gone (its directory deleted, or the
                        # filesystem unmounted): said once, as macOS says it.
                        self._wd.pop(wd, None)
                        if self._path.get(path) == wd:
                            del self._path[path]
                            self._own.discard(path)
                            out.append(("gone", path, None))
                        self._release_inotify()
                    elif path in self._own:
                        if mask & (IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB):
                            out.append(("file", path, "write"))
                        if mask & (IN_DELETE_SELF | IN_MOVE_SELF) and self._path.get(path) == wd:
                            # Replaced or removed: the path, if it is there again, is another file.
                            self.unwatch(path)
                            out.append(("gone", path, None))
                    elif mask & (IN_DELETE_SELF | IN_MOVE_SELF):
                        if mask & IN_MOVE_SELF and self._path.get(path) == wd:
                            # A directory moved away keeps its watch under
                            # its new name, which is no longer this path's.
                            self._wd.pop(wd, None)
                            del self._path[path]
                            _libc.inotify_rm_watch(self.ifd, wd)
                            out.append(("gone", path, None))
                    elif mask & (IN_CREATE | IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO):
                        out.append(("dir", path, name))
                    elif mask & (IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB) and name:
                        out.append(("file", os.path.join(path, name), "write"))

        def wait(self, timeout=None):
            out = []
            for key, _ in self.sel.select(self._timeout(timeout)):
                kind, val = key.data
                if kind == "inotify":
                    out += self._inotify()
                elif kind == "wake":
                    out += self._drain_wake()
                elif kind == "pid":
                    self.unwatch_pid(val)
                    out.append(("pid", val, None))
                else:
                    out.append(("read", val, None))
            return self._heard(out) + self._fired()

        def close(self):
            for pid in list(self._pidfd):
                self.unwatch_pid(pid)
            if self.ifd >= 0:
                os.close(self.ifd)
            self.sel.close()
            self._close_wake()
