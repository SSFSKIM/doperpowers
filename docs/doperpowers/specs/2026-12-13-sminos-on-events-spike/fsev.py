"""Minimal macOS FSEvents watcher through ctypes (stdlib only).

The stream is delivered on a private serial dispatch queue (FSEventStreamSetDispatchQueue;
FSEventStreamScheduleWithRunLoop is deprecated since macOS 13). The C callback runs on a
libdispatch worker thread; ctypes acquires the GIL for it (PyGILState_Ensure), so the
callback is ordinary Python. It only copies the batch into a deque and writes one byte to
a self-pipe, so a selector loop elsewhere can wait on the pipe's read end together with
sockets, kqueue fds and timers.
"""
import ctypes
import ctypes.util
import os
import threading
import time
from collections import deque

CS = ctypes.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
CF = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
SYS = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

# --- create flags
NoDefer = 0x02
WatchRoot = 0x04
IgnoreSelf = 0x08
FileEvents = 0x10
MarkSelf = 0x20
UseCFTypes = 0x01
UseExtendedData = 0x40

# --- event flags
FLAGS = {
    0x1: "MustScanSubDirs", 0x2: "UserDropped", 0x4: "KernelDropped",
    0x8: "EventIdsWrapped", 0x10: "HistoryDone", 0x20: "RootChanged",
    0x40: "Mount", 0x80: "Unmount", 0x100: "Created", 0x200: "Removed",
    0x400: "InodeMetaMod", 0x800: "Renamed", 0x1000: "Modified",
    0x2000: "FinderInfoMod", 0x4000: "ChangeOwner", 0x8000: "XattrMod",
    0x10000: "IsFile", 0x20000: "IsDir", 0x40000: "IsSymlink",
    0x80000: "OwnEvent", 0x100000: "IsHardlink", 0x200000: "IsLastHardlink",
    0x400000: "Cloned",
}
MustScanSubDirs, UserDropped, KernelDropped = 0x1, 0x2, 0x4
Created, Removed, Renamed, Modified, IsFile, IsDir = 0x100, 0x200, 0x800, 0x1000, 0x10000, 0x20000


def flagnames(f):
    return "|".join(n for b, n in FLAGS.items() if f & b)


kCFStringEncodingUTF8 = 0x08000100
SinceNow = 0xFFFFFFFFFFFFFFFF

CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                            ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_uint32),
                            ctypes.POINTER(ctypes.c_uint64))

CF.CFStringCreateWithCString.restype = ctypes.c_void_p
CF.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
CF.CFArrayCreate.restype = ctypes.c_void_p
CF.CFArrayCreate.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_long, ctypes.c_void_p]
CF.CFRelease.argtypes = [ctypes.c_void_p]
kCFTypeArrayCallBacks = ctypes.c_void_p.in_dll(CF, "kCFTypeArrayCallBacks")

CS.FSEventStreamCreate.restype = ctypes.c_void_p
CS.FSEventStreamCreate.argtypes = [ctypes.c_void_p, CALLBACK, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_uint64, ctypes.c_double, ctypes.c_uint32]
for name in ("FSEventStreamStart",):
    getattr(CS, name).restype = ctypes.c_bool
    getattr(CS, name).argtypes = [ctypes.c_void_p]
for name in ("FSEventStreamStop", "FSEventStreamInvalidate", "FSEventStreamRelease",
             "FSEventStreamFlushSync", "FSEventStreamFlushAsync"):
    getattr(CS, name).restype = None
    getattr(CS, name).argtypes = [ctypes.c_void_p]
CS.FSEventStreamSetDispatchQueue.restype = None
CS.FSEventStreamSetDispatchQueue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
CS.FSEventsGetCurrentEventId.restype = ctypes.c_uint64
CS.FSEventStreamGetLatestEventId.restype = ctypes.c_uint64
CS.FSEventStreamGetLatestEventId.argtypes = [ctypes.c_void_p]

SYS.dispatch_queue_create.restype = ctypes.c_void_p
SYS.dispatch_queue_create.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
SYS.dispatch_release.argtypes = [ctypes.c_void_p]
SYS.dispatch_sync_f.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
SYS.dispatch_sync_f.restype = None
# free(NULL) is a no-op C function of the dispatch_function_t shape: dispatch_sync_f(queue, NULL, free)
# waits for any callback already running on the serial queue, without needing the GIL (ctypes
# releases the GIL around the call, so a callback waiting for the GIL can finish).
_NOOP = ctypes.cast(SYS.free, ctypes.c_void_p)


class FSEventsWatcher:
    """events() drains [(t_recv_monotonic, path, flags, event_id), ...]; fileno() is pollable."""

    def __init__(self, paths, latency=0.0, flags=FileEvents | NoDefer, since=SinceNow,
                 on_batch=None):
        self._q = deque()
        self._rfd, self._wfd = os.pipe()
        os.set_blocking(self._rfd, False)
        os.set_blocking(self._wfd, False)
        self.on_batch = on_batch
        self.batches = 0
        self.callback_thread_ids = set()
        self._cb = CALLBACK(self._callback)  # keep a reference for the stream's lifetime
        cfstrs = [CF.CFStringCreateWithCString(None, os.fsencode(p), kCFStringEncodingUTF8)
                  for p in paths]
        arr_t = ctypes.c_void_p * len(cfstrs)
        arr = CF.CFArrayCreate(None, arr_t(*cfstrs), len(cfstrs), ctypes.addressof(kCFTypeArrayCallBacks))
        for s in cfstrs:
            CF.CFRelease(s)
        self._stream = CS.FSEventStreamCreate(None, self._cb, None, arr, since, latency, flags)
        CF.CFRelease(arr)
        if not self._stream:
            raise OSError("FSEventStreamCreate failed")
        self._queue = SYS.dispatch_queue_create(b"spike.fsevents", None)
        CS.FSEventStreamSetDispatchQueue(self._stream, self._queue)
        if not CS.FSEventStreamStart(self._stream):
            raise OSError("FSEventStreamStart failed")

    def _callback(self, stream, info, n, paths, flags, ids):
        t = time.monotonic()
        self.callback_thread_ids.add(threading.get_ident())
        batch = [(t, paths[i].decode("utf-8", "surrogateescape"), flags[i], ids[i]) for i in range(n)]
        self.batches += 1
        self._q.extend(batch)
        if self.on_batch:
            self.on_batch(batch)
        try:
            os.write(self._wfd, b"x")
        except BlockingIOError:
            pass  # pipe full: reader is behind, a wakeup is already pending

    def fileno(self):
        return self._rfd

    def events(self):
        try:
            while os.read(self._rfd, 4096):
                pass
        except BlockingIOError:
            pass
        out = []
        while self._q:
            out.append(self._q.popleft())
        return out

    def flush(self):
        CS.FSEventStreamFlushSync(self._stream)

    def close(self):
        if self._stream:
            CS.FSEventStreamStop(self._stream)
            CS.FSEventStreamInvalidate(self._stream)
            SYS.dispatch_sync_f(self._queue, None, _NOOP)  # barrier: no callback in flight after this
            CS.FSEventStreamRelease(self._stream)
            self._stream = None
            SYS.dispatch_release(self._queue)
            os.close(self._rfd)
            os.close(self._wfd)
