"""The engine's session registry read whole, as the tests' reference reader:
the record of every session whose process runs, by session id, a spare's
left out (sminos.engine_spare), the newest (updatedAt) of a session with
two. Production reads presence from the projection's sessions layer
(sminos_projection.Sessions.live); this is what the tests compare it with
(test_projection's Engine.agree) and how a test that runs no projection
gives the session plane its `live`. The scripts directory must be on
sys.path before it is imported."""

import json
import os
import time

import sminos

IDENTITY_EVERY = 10.0     # s: how stale a running pid's identity may be (its start time read this often)


class Records:
    """The registry, read only where it changed."""

    def __init__(self, clock=time.monotonic):
        self.files = {}      # path → (mtime_ns, size, record)
        self.same = {}       # (pid, procStart) → (whether the pid is that process, when that was read)
        self.clock = clock

    def scan(self):
        live = {}
        seen = set()
        for path, owners in sminos.engine_record_paths(fresh=True):
            seen.add(path)
            try:
                st = os.stat(path)
            except OSError:
                continue
            held = self.files.get(path)
            if held is None or held[:2] != (st.st_mtime_ns, st.st_size):
                try:
                    with open(path) as f:
                        rec = json.load(f)
                except (OSError, ValueError):
                    rec = None
                held = self.files[path] = (st.st_mtime_ns, st.st_size, rec if isinstance(rec, dict) else None)
            rec = held[2]
            sid = rec.get("sessionId") if rec else None
            if isinstance(sid, str) and sminos.speaks_for(owners, rec) and not sminos.engine_spare(rec) \
                    and self.running(rec):
                old = live.get(sid)
                if old is None or (rec.get("updatedAt") or 0) > (old.get("updatedAt") or 0):
                    live[sid] = rec
        for path in set(self.files) - seen:
            del self.files[path]
        held = {(r.get("pid"), r.get("procStart")) for _, _, r in self.files.values() if r}
        self.same = {k: v for k, v in self.same.items() if k in held}
        return live

    def running(self, rec):
        """The record's pid is alive and is the process the record describes.
        The identity (the process's start time against the record's, read
        afresh) is read again every IDENTITY_EVERY, and at once once the pid
        is seen dead: a pid reused between two polls, alive at both, is found
        out within that bound. Polls between reads cost an os.kill each."""
        pid = rec.get("pid")
        if not sminos.pid_alive(pid):
            self.same = {k: v for k, v in self.same.items() if k[0] != pid}
            return False
        key, now = (pid, rec.get("procStart")), self.clock()
        held = self.same.get(key)
        if held is None or now - held[1] >= IDENTITY_EVERY:
            held = self.same[key] = (sminos.same_process(rec, fresh=True), now)
        return held[0]
