"""An attempt's directory (`store/attempts/<job>-<attempt>/`), where the runner and the attempt's supervisor meet.

Two things exclude each other for good, whoever dies when: `refused.json` (the command never starts) and `began` (it was
started, once). Both are made under the lock of `claim`, each only where the other is not, and `began` only where
`launch.json` says what to run. `began` is locked by the supervisor from before it has its name, so `began` with its lock
free means the supervisor is gone."""

import contextlib
import fcntl
import json
import os
import pathlib
import time

from .. import wire


@contextlib.contextmanager
def claim(at):
    with open(pathlib.Path(at) / "claim", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def read(path):
    """The JSON in `path`, or None: a file of a record is there whole or not at all."""
    try:
        return json.loads(pathlib.Path(path).read_bytes())
    except (FileNotFoundError, NotADirectoryError):
        return None


def refuse(at, why, job_fault, now):
    """The attempt will never be launched, whatever still tries to; False when it was."""
    at = pathlib.Path(at)
    with claim(at):
        if (at / "began").exists():
            return False
        if not (at / "refused.json").exists():
            wire.write_durably(at / "refused.json", {"why": why, "job_fault": bool(job_fault), "at": now})
        return True


def withdraw(at):
    """No supervisor on its way finds anything to run any more, so the workspace may be prepared (again); False when the
    command was started."""
    at = pathlib.Path(at)
    with claim(at):
        if (at / "began").exists():
            return False
        (at / "launch.json").unlink(missing_ok=True)
        return True


def begin(at, now):
    """(the locked file `began`, made by this call; what to run), or None: the attempt was refused, withdrawn or begun
    before. The lock is held until the file is closed, so for the life of the process that keeps it."""
    at = pathlib.Path(at)
    with claim(at):
        plan = read(at / "launch.json")
        if not plan or (at / "refused.json").exists() or (at / "began").exists():
            return None
        aside = at / f".began.{os.getpid()}"
        f = open(aside, "w")
        fcntl.flock(f, fcntl.LOCK_EX)
        json.dump({"at": now, "pid": os.getpid()}, f)
        f.flush()
        os.fsync(f.fileno())
        os.link(aside, at / "began")   # fails where the name exists, as O_EXCL does
        os.unlink(aside)
        wire.sync_dir(at)
        return f, plan


def starting(at, pid, birth):
    """Said by a command's process before it becomes the command: where no control group holds the job, whoever has to end
    what a supervisor left goes by it."""
    with open(pathlib.Path(at) / "started", "a") as f:
        f.write(f"{pid} {birth}\n")


def started(at):
    try:
        lines = (pathlib.Path(at) / "started").read_text().splitlines()
    except FileNotFoundError:
        return []
    return [(int(pid), birth) for pid, _, birth in (line.partition(" ") for line in lines) if birth]


@contextlib.contextmanager
def when_over(at):
    """Waits until the supervisor of a begun attempt is gone, and keeps its lock meanwhile."""
    with open(pathlib.Path(at) / "began") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def locked(path):
    """Whether some process holds the lock of `path`."""
    try:
        with open(path) as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True


def same(f, path):
    """Whether the open file `f` is what is at `path` now."""
    try:
        return os.path.samestat(os.fstat(f.fileno()), os.stat(path))
    except OSError:
        return False


def shared(path):
    """The file `path`, made if missing, open with a shared lock on it. OSError when that cannot be had now."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        f = open(path, "a")
    except PermissionError:
        f = open(path)
    for left in range(10, -1, -1):
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return f
        except OSError:              # whoever only looks whether it is held has it for an instant
            if not left:
                f.close()
                raise
            time.sleep(0.02)


def stop(at, why):
    """Tells the supervisor to end the job: it looks for this file. The first reason stays."""
    path = pathlib.Path(at) / "stop"
    if not path.exists():
        wire.write_durably(path, why)


def replace(path, data):
    """`path` holds the JSON `data`, whole for whoever reads it, not necessarily on the disk."""
    path = pathlib.Path(path)
    aside = path.with_name(f".{path.name}.{os.getpid()}")
    aside.write_text(json.dumps(data))
    os.replace(aside, path)
