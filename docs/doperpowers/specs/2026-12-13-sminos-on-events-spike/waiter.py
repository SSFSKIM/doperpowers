"""Prototype: one waiter loop for files, directories, pids, deadlines and sockets.

macOS: one kqueue (EVFILT_VNODE per watched dir/file fd, EVFILT_PROC, EVFILT_READ).
Linux: one epoll (selectors) holding an inotify fd, pidfds and sockets.
Deadlines are a heap that sets the wait timeout on both.

Events are hints, normalized to what a consumer needs to act on:
  ("dir", path, name|None)   entries of `path` changed (name known on Linux, None on macOS): rescan it
  ("file", path, "write")    content may have grown: read from your offset to EOF
  ("file", path, "gone")     deleted / renamed away / replaced: drop it, rescan its dir
  ("pid", pid, None)         process exited
  ("timer", token, None)     deadline reached
  ("read", obj, None)        a registered socket/fd is readable
  ("overflow", None, None)   events were lost: rescan everything you track
The consumer never trusts an event's detail beyond "look here"; it re-reads state from disk.
"""
import heapq
import itertools
import os
import select
import sys
import time

LINUX = sys.platform.startswith("linux")


class _Base:
    def __init__(self):
        self._timers = []
        self._seq = itertools.count()

    def call_at(self, deadline, token):
        heapq.heappush(self._timers, (deadline, next(self._seq), token))

    def _timeout(self, cap):
        if not self._timers:
            return cap
        t = max(0.0, self._timers[0][0] - time.monotonic())
        return t if cap is None else min(t, cap)

    def _due(self):
        now, out = time.monotonic(), []
        while self._timers and self._timers[0][0] <= now:
            out.append(("timer", heapq.heappop(self._timers)[2], None))
        return out


if not LINUX:
    O_EVTONLY = getattr(os, "O_EVTONLY", 0x8000)
    _VN = (select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND | select.KQ_NOTE_DELETE |
           select.KQ_NOTE_RENAME | select.KQ_NOTE_REVOKE)

    class Waiter(_Base):
        def __init__(self):
            super().__init__()
            self.kq = select.kqueue()
            self._fd = {}      # fd -> (kind, path)
            self._path = {}    # path -> fd
            self._readers = {}

        def _vnode(self, path, kind):
            if path in self._path:
                return
            fd = os.open(path, O_EVTONLY | os.O_CLOEXEC)
            self.kq.control([select.kevent(fd, select.KQ_FILTER_VNODE,
                                           select.KQ_EV_ADD | select.KQ_EV_CLEAR, _VN)], 0)
            self._fd[fd] = (kind, path)
            self._path[path] = fd

        def watch_dir(self, path):
            self._vnode(path, "dir")

        def watch_file(self, path):
            self._vnode(path, "file")

        def unwatch(self, path):
            fd = self._path.pop(path, None)
            if fd is not None:
                del self._fd[fd]
                os.close(fd)  # closing the fd removes its knote

        def watch_pid(self, pid):
            """Raises ProcessLookupError if pid is already gone."""
            self.kq.control([select.kevent(pid, select.KQ_FILTER_PROC,
                                           select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                           select.KQ_NOTE_EXIT)], 0)

        def add_reader(self, obj):
            fd = obj if isinstance(obj, int) else obj.fileno()
            self._readers[fd] = obj
            self.kq.control([select.kevent(fd, select.KQ_FILTER_READ, select.KQ_EV_ADD)], 0)

        def remove_reader(self, obj):
            fd = obj if isinstance(obj, int) else obj.fileno()
            self._readers.pop(fd, None)
            self.kq.control([select.kevent(fd, select.KQ_FILTER_READ, select.KQ_EV_DELETE)], 0)

        def wait(self, timeout=None):
            out = []
            for e in self.kq.control(None, 256, self._timeout(timeout)):
                if e.filter == select.KQ_FILTER_PROC:
                    out.append(("pid", e.ident, None))
                elif e.filter == select.KQ_FILTER_READ:
                    out.append(("read", self._readers.get(e.ident, e.ident), None))
                elif e.filter == select.KQ_FILTER_VNODE and e.ident in self._fd:
                    kind, path = self._fd[e.ident]
                    gone = e.fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME | select.KQ_NOTE_REVOKE)
                    if kind == "dir":
                        out.append(("gone", path, None) if gone else ("dir", path, None))
                    else:
                        if e.fflags & (select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND):
                            out.append(("file", path, "write"))
                        if gone:
                            out.append(("file", path, "gone"))
                            self.unwatch(path)
            return out + self._due()

else:
    import ctypes
    import ctypes.util
    import selectors
    import struct

    _libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
    _libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
    _libc.inotify_rm_watch.argtypes = [ctypes.c_int, ctypes.c_int]
    IN_MODIFY, IN_ATTRIB, IN_CLOSE_WRITE, IN_MOVED_FROM, IN_MOVED_TO = 0x2, 0x4, 0x8, 0x40, 0x80
    IN_CREATE, IN_DELETE, IN_DELETE_SELF, IN_MOVE_SELF, IN_Q_OVERFLOW = 0x100, 0x200, 0x400, 0x800, 0x4000
    IN_IGNORED, IN_ONLYDIR, IN_ISDIR = 0x8000, 0x01000000, 0x40000000
    # Directory watches report children's appends too (IN_MODIFY with a name), so files
    # need no watch of their own: one watch per directory covers the tree level.
    _DIRMASK = (IN_MODIFY | IN_CLOSE_WRITE | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE |
                IN_DELETE | IN_DELETE_SELF | IN_MOVE_SELF | IN_ONLYDIR)
    _HDR = struct.Struct("iIII")

    class Waiter(_Base):
        def __init__(self):
            super().__init__()
            self.sel = selectors.DefaultSelector()
            self.ifd = _libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if self.ifd < 0:
                raise OSError(ctypes.get_errno(), "inotify_init1")
            self.sel.register(self.ifd, selectors.EVENT_READ, ("inotify", None))
            self._wd = {}
            self._path = {}

        def watch_dir(self, path):
            wd = _libc.inotify_add_watch(self.ifd, os.fsencode(path), _DIRMASK)
            if wd < 0:
                e = ctypes.get_errno()
                raise OSError(e, os.strerror(e), path)  # ENOSPC: max_user_watches reached
            self._wd[wd] = path
            self._path[path] = wd

        def watch_file(self, path):
            """Files are covered by their directory's watch; watch the parent."""
            self.watch_dir(os.path.dirname(path))

        def unwatch(self, path):
            wd = self._path.pop(path, None)
            if wd is not None:
                _libc.inotify_rm_watch(self.ifd, wd)

        def watch_pid(self, pid):
            fd = os.pidfd_open(pid)  # ProcessLookupError if gone
            self.sel.register(fd, selectors.EVENT_READ, ("pid", pid))

        def add_reader(self, obj):
            self.sel.register(obj, selectors.EVENT_READ, ("read", obj))

        def remove_reader(self, obj):
            self.sel.unregister(obj)

        def _inotify(self):
            out = []
            while True:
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
                        self._wd.pop(wd, None)
                        self._path.pop(path, None)
                        continue
                    if mask & (IN_DELETE_SELF | IN_MOVE_SELF):
                        out.append(("gone", path, None))
                    elif mask & (IN_CREATE | IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO):
                        out.append(("dir", path, name))
                    elif mask & (IN_MODIFY | IN_CLOSE_WRITE) and name:
                        out.append(("file", os.path.join(path, name), "write"))
                    # repeated identical events are already merged by the kernel

        def wait(self, timeout=None):
            out = []
            for key, _ in self.sel.select(self._timeout(timeout)):
                kind, val = key.data
                if kind == "inotify":
                    out += self._inotify()
                elif kind == "pid":
                    self.sel.unregister(key.fileobj)
                    os.close(key.fd)
                    out.append(("pid", val, None))
                else:
                    out.append(("read", val, None))
            return out + self._due()
