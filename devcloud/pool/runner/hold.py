"""`python3 -m pool.runner.hold <the lock's file> <the runner's directory>`: keeps the lock of the queue a machine had
before it joined the pool, waiting for it as anybody in that queue does, until it is ended. `holding` in the runner's
directory is locked while it has it, `holder`, with its process id, while it lives."""

import fcntl
import os
import pathlib
import signal
import sys


def main(lock, base):
    holder = open(pathlib.Path(base) / "holder", "a")
    fcntl.flock(holder, fcntl.LOCK_EX)
    holder.truncate(0)
    holder.write(str(os.getpid()))
    holder.flush()
    path = pathlib.Path(lock).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    held = open(path, "a")
    fcntl.flock(held, fcntl.LOCK_EX)
    holding = open(pathlib.Path(base) / "holding", "w")
    fcntl.flock(holding, fcntl.LOCK_EX)
    while True:
        signal.pause()


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
