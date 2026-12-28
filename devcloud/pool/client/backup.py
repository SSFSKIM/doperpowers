"""`devcloud pool backup`: the coordinator's record copied to this Mac, so that losing its machine loses no job that a
runner still knows. `--install` has launchd do it every minute; it is for a Mac that is always on."""

import contextlib
import datetime
import fcntl
import hashlib
import os
import pathlib
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import zlib

from .. import wire
from .common import REFUSED, UNREACHABLE, ClientError, settings_path

LABEL = "com.doperpowers.devcloud-pool-"
INTERVAL = {"backup": 60, "sweep": 600}
DAYS = 7
CLONE = ".claude/plugins/marketplaces/doperpowers/devcloud"


def place():
    return pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share") / "devcloud-pool-record"


def backup(link):
    """`record.sqlite`, the newest whole copy, and the last one of each of the days before."""
    at = place()
    at.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(at / "lock", "w") as lock:        # else an older copy could take a newer one's place, which the coordinator counts on already
        fcntl.flock(lock, fcntl.LOCK_EX)
        _backup(link, at)


def _backup(link, at):
    new, kept = at / f".new.{os.getpid()}", at / "record.sqlite"
    try:
        copy, came = _fetch(link, kept, new)
        try:
            with contextlib.closing(sqlite3.connect(f"file:{new}?mode=ro&immutable=1", uri=True)) as record:
                whole = record.execute("PRAGMA quick_check").fetchone()[0] == "ok" and record.execute("SELECT 1 FROM meta").fetchone()
        except sqlite3.Error:
            whole = False
        if not whole:
            raise ClientError(UNREACHABLE, f"what the coordinator sent is not a whole record; the copy from before stays in {kept}")
        if kept.exists():
            made = datetime.date.fromtimestamp(kept.stat().st_mtime)
            if made != datetime.date.today():
                os.replace(kept, at / f"record-{made}.sqlite")
        os.replace(new, kept)
        wire.sync_dir(at)
    finally:
        new.unlink(missing_ok=True)
    link.call("POST", "/v1/backup", {"copy": copy})       # only now does the coordinator count on it
    for old in sorted(at.glob("record-*.sqlite"))[:-DAYS]:
        old.unlink()
    print(f"{kept}: {kept.stat().st_size} bytes, of which {came} came")


def _fetch(link, kept, new):
    """(this copy's name, the bytes that came). Of a record of hundreds of megabytes a minute changes some hundred
    kilobytes, so only the blocks come that the last copy lacks: all of it every minute filled the line of the house."""
    private = {"opener": lambda name, flags: os.open(name, flags, 0o600)}
    try:
        headers, data = link.fetch("/v1/backup/changes", "POST", wire.digests(kept) if kept.exists() else b"", timeout=180)
    except ClientError as error:
        if error.code != REFUSED:
            raise
        headers, data = link.fetch("/v1/backup", timeout=180)        # a coordinator from before there was the other
        with open(new, "wb", **private) as f:
            f.write(data)
    else:
        with open(new, "wb", **private):
            pass
        if kept.exists():
            shutil.copyfile(kept, new)
        try:
            size, changes = int(headers["X-Size"]), memoryview(zlib.decompress(data))
        except zlib.error:
            size, changes = 0, b""
        with open(new, "r+b") as f:
            while changes:
                at, n = int.from_bytes(changes[:4], "big"), int.from_bytes(changes[4:8], "big")
                f.seek(at * wire.BLOCK)
                f.write(changes[8:8 + n])
                changes = changes[8 + n:]
            f.truncate(size)
        with open(new, "rb") as f:
            if hashlib.file_digest(f, "blake2b").hexdigest() != headers["X-Whole"]:
                os.truncate(new, 0)     # no record at all, then
    with open(new, "rb") as f:
        os.fsync(f.fileno())
    return headers["X-Copy"], len(data)


def _program():
    """The marketplace clone's devcloud, which follows updates, once it has the pool; else the one that runs now."""
    clone = pathlib.Path.home() / CLONE
    if (clone / "pool").is_dir():
        return str(clone / "bin/devcloud")
    return os.environ.get("DEVCLOUD_BIN") or str(pathlib.Path(__file__).resolve().parents[2] / "bin/devcloud")


def install(what="backup", file=None, run=subprocess.run):
    if sys.platform != "darwin":
        raise ClientError(REFUSED, f"--install writes a launchd agent, for a Mac. Elsewhere run `devcloud pool {what}` every {INTERVAL[what]} s")
    log, label = str(place() / ("log" if what == "backup" else f"{what}.log")), LABEL + what
    agents = pathlib.Path.home() / "Library/LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    path = agents / f"{label}.plist"
    path.write_bytes(plistlib.dumps({
        "Label": label, "ProgramArguments": [_program(), "pool", what, *(["--file", os.path.abspath(file)] if file else [])], "StartInterval": INTERVAL[what], "RunAtLoad": True,
        "EnvironmentVariables": {**{name: os.environ[name] for name in ("PATH", "HOME", "XDG_DATA_HOME", "DEVCLOUD_PROFILE", "DEVCLOUD_SEED_FILE") if os.environ.get(name)},
                                 "DEVCLOUD_POOL_FILE": str(settings_path())},
        "StandardOutPath": "/dev/null", "StandardErrorPath": log}))
    domain = f"gui/{os.getuid()}"
    run(["launchctl", "bootout", f"{domain}/{label}"], capture_output=True)
    if run(["launchctl", "bootstrap", domain, str(path)], capture_output=True).returncode:
        raise ClientError(REFUSED, f"launchctl did not load {path}")
    print(f"the record is copied to {place()} every minute; what fails is in {log}" if what == "backup" else
          f"machines the record does not know are looked for every ten minutes; what is found is in {log}")
