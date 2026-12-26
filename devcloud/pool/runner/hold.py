"""`python3 -m pool.runner.hold <the runner's directory>`: keeps the lock of the queue a machine had before it joined the
pool, waiting for it as anybody in that queue does.

Which lock: the path in `hold` there, which the runner writes, and changes only when nothing of the pool runs here; with an
empty `hold` nothing is held and this ends. `holding` is locked while it has a lock and says which (`{"lock", "file"}`), since
the path alone would not: a file put in its place later is another lock. `holder`, with its process id, is locked while it
lives."""

import fcntl
import json
import os
import pathlib
import sys
import threading
import time

from . import record

LOOK_S = 0.5
UNIT = "devcloud-pool-lock.service"


def wanted(base):
    """The path of the lock to be held, "" for none, None while nobody has said."""
    try:
        return (base / "hold").read_text()
    except FileNotFoundError:
        return None


def held(base):
    """The path of the lock that is held, or None: `holding` as whoever is not the holder reads it."""
    if not record.locked(base / "holding"):
        return None
    try:
        said = json.loads((base / "holding").read_bytes())
        there = os.stat(said["lock"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return said["lock"] if said["file"] == [there.st_dev, there.st_ino] else None


def main(base):
    base = pathlib.Path(base)
    holder = open(base / "holder", "a")
    fcntl.flock(holder, fcntl.LOCK_EX)
    holder.truncate(0)
    holder.write(str(os.getpid()))
    holder.flush()
    while (path := wanted(base)) is None:
        time.sleep(LOOK_S)
    if not path:
        return 0
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "a")

    def watch():
        """Another lock is wanted, or this file is that lock no longer: all over again, which lets go of everything. It is
        noticed in a thread, since the wait below ends only when the lock is there."""
        while wanted(base) in (path, None) and record.same(lock, path):
            time.sleep(LOOK_S)
        os.execv(sys.executable, [sys.executable, "-m", "pool.runner.hold", str(base)])
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    fcntl.flock(lock, fcntl.LOCK_EX)
    holding = open(base / "holding", "a")
    holding.truncate(0)
    stat = os.fstat(lock.fileno())
    holding.write(json.dumps({"lock": path, "file": [stat.st_dev, stat.st_ino]}))
    holding.flush()
    fcntl.flock(holding, fcntl.LOCK_EX)
    watcher.join()
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
