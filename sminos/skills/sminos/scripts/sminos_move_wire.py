#!/usr/bin/env python3
"""sminos_move_wire — what both ends of a session's move have in common: the
frames on the connection, how a file is known, and how a folder is read
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D4 and X4).

Imports nothing of sminos.py and runs on Python 3.9: the far end may be started
with the system's interpreter.

How a file is known. Up to BLOCK bytes by its git blob id, so that a worktree's
file is found in the other clone's object store by the same name; above it by
its grid, the SHA-256 of each BLOCK of it, and `id` is the hash of the grid. A
grid lets a grown transcript send its new end alone.

An entry is what one end knows of one path under a unit's root:

    ["f", mode, size, mtime_ns, id, grid or None, ino, ctime_ns]
    ["l", target]
    ["d", mode]

`same` compares two of them by what they are, never by their times. `sig` is
the cheap evidence that a file read once still is what it was: inode, mode, size,
modification and change time. The change time is what a program that puts an old
modification time back cannot hide; a rename moves it too, and then the content
is read again. An entry whose change time is 0 is vouched for by its content alone.
"""

import errno
import fcntl
import hashlib
import io
import json
import os
import platform
import re
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zlib

V = 1
BLOCK = 1 << 20
ANCHOR = 32
HEAD_Z = 1 << 31
ABSENT = (FileNotFoundError, NotADirectoryError)   # the two errors that say a thing is not there; any other says nothing


class Refused(Exception):
    """It cannot be done; str() is one plain sentence that says why."""


class LinkLost(Exception):
    """The connection to the other end ended. Every step can be made again."""


class Cancelled(Exception):
    """The caller asked for the copy to stop."""


class FarError(Exception):
    """The other end failed at something; str() is what it said."""


# ------------------------------------------------------------------- frames

def pack_head(head):
    raw = json.dumps(head, separators=(",", ":")).encode()
    if len(raw) > 2048:
        z = zlib.compress(raw, 1)
        return z, len(z) | HEAD_Z
    return raw, len(raw)


def write_frame(f, head, payload=b""):
    raw, n = pack_head(head)
    f.write(struct.pack(">II", n, len(payload)) + raw)
    if payload:
        f.write(payload)


class Heeded(io.RawIOBase):
    """A stream that knows since when it has been waiting for a byte (`since`; None while it is not)."""

    def __init__(self, raw):
        self.raw, self.since = raw, None

    def readable(self):
        return True

    def readinto(self, b):
        self.since = time.monotonic()
        try:
            return self.raw.readinto(b)
        finally:
            self.since = None

    def waited(self):
        since = self.since
        return time.monotonic() - since if since else 0


def read_exact(f, n):
    parts = []
    while n:
        got = f.read(min(n, 4 << 20))
        if not got:
            raise LinkLost("the connection ended in the middle of a message")
        parts.append(got)
        n -= len(got)
    return parts[0] if len(parts) == 1 else b"".join(parts)


def read_frame(f):
    """(head, payload), or None where the other end closed between frames."""
    first = f.read(8)
    if not first:
        return None
    if len(first) < 8:
        first += read_exact(f, 8 - len(first))
    n, m = struct.unpack(">II", first)
    raw = read_exact(f, n & ~HEAD_Z)
    if n & HEAD_Z:
        raw = zlib.decompress(raw)
    return json.loads(raw), read_exact(f, m) if m else b""


def squeeze(data):
    """(flag, bytes): compressed where that is worth it, judged by a piece from the middle."""
    if len(data) > 1 << 16:
        at = len(data) // 2
        piece = data[at:at + 16384]
        if len(zlib.compress(piece, 1)) > len(piece) * 0.93:
            return 0, data
    z = zlib.compress(data, 1)
    return (1, z) if len(z) < len(data) else (0, data)


# ----------------------------------------------------------------- contents

def blob_id(data):
    h = hashlib.sha1(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def block_id(data):
    return hashlib.sha256(data).hexdigest()[:40]


def grid_id(grid, size):
    return "%d:%s" % (size, hashlib.sha256("".join(grid).encode()).hexdigest()[:40])


def file_id(path):
    """(id, grid or None) of a file's content now."""
    with open(path, "rb") as f:
        data = f.read(BLOCK + 1)
    if len(data) <= BLOCK:
        return blob_id(data), None
    grid, size = grid_of(path)
    return grid_id(grid, size), grid


def grid_of(path):
    with open(path, "rb") as f:
        return grid_from(f)


def grid_from(f, upto=1 << 62):
    """(grid, bytes) of what `f` holds from where it stands, `upto` bytes of it at most."""
    grid, size = [], 0
    while size < upto:
        data = f.read(min(BLOCK, upto - size))
        if not data:
            break
        grid.append(block_id(data))
        size += len(data)
    return grid, size


def start_id(path, size):
    """The id a file would have if it ended after `size` bytes."""
    with open(path, "rb") as f:
        return blob_id(f.read(size)) if size <= BLOCK else grid_id(*grid_from(f, size))


def anchors_of(path, size):
    """The first bytes of each block: they tell in microseconds whether a file still stands on its old grid, and
    find where a block went when a row was cut out before it."""
    out = []
    with open(path, "rb", buffering=0) as f:
        for at in range(0, size, BLOCK):
            f.seek(at)
            out.append(f.read(ANCHOR).hex())
    return out


def entry_of(st, ident, grid):
    return ["f", stat.S_IMODE(st.st_mode), st.st_size, st.st_mtime_ns, ident, grid, st.st_ino, st.st_ctime_ns]


def same(a, b):
    """Whether two entries are the same thing to whoever opens the path."""
    if not a or not b or a[0] != b[0]:
        return False
    if a[0] == "f":
        return a[1] == b[1] and a[2] == b[2] and a[4] == b[4]
    return a[1] == b[1]


def digest(entries):
    """One hash over everything a unit holds, times left out."""
    h = hashlib.sha256()
    for rel in sorted(entries):
        e = entries[rel]
        what = [e[0], e[1], e[2], e[4]] if e[0] == "f" else e
        h.update(json.dumps([rel, what]).encode())
    return h.hexdigest()


# ------------------------------------------------------------------ folders

def at(root, rel):
    return root + "/" + rel if rel else root


def mapped(path):
    """A path as the source names it, on this machine: the same one (D4). The tests, whose two machines are two
    folders of one, set SMINOS_MOVE_MAP to `<there>=<here>`."""
    there, _, here = os.environ.get("SMINOS_MOVE_MAP", "").partition("=")
    if there and (path == there or path.startswith(there + "/")):
        return here + path[len(there):]
    return path


def temp():
    """(name, folder): the temporary folder's one name at both ends of a move, and the folder it is here. macOS resolves
    /tmp to /private/tmp; a Linux machine that takes sessions has that name as a link to /tmp. The tests set
    SMINOS_MOVE_TMP to `<name>=<folder>`."""
    name, _, folder = (os.environ.get("SMINOS_MOVE_TMP") or "/private/tmp=/tmp").partition("=")
    return name, os.path.realpath(folder)


def named_here(path):
    """`path`, by the temporary folder's one name where it leads into that and this machine has the name."""
    name, folder = temp()
    if (path == folder or path.startswith(folder + "/")) and os.path.realpath(name) == folder:
        return name + path[len(folder):]
    return path


def real(path):
    """The one path of a thing, the same at both ends: `realpath`, but for the temporary folder's name."""
    return named_here(os.path.realpath(path))


def system():
    """What of this machine decides whether what is carried works on it: {os, cpu, temp: its temporary folder by the name
    a move uses, temp_is: and by its own}."""
    cpu = platform.machine().lower()
    folder = temp()[1]
    return {"os": sys.platform, "cpu": {"aarch64": "arm64", "amd64": "x86_64"}.get(cpu, cpu), "temp": named_here(folder), "temp_is": folder}


def folds(path):
    """Whether names that differ in case alone are one name in the folder `path`, by a name that is there."""
    while path != "/":
        up, name = os.path.split(path)
        if re.search("[a-zA-Z]", name):
            try:
                return os.path.samestat(os.lstat(path), os.lstat(os.path.join(up, name.swapcase())))
            except OSError:
                return False
        path = up
    return False


def bad_rel(rel):
    """Whether a path from the other end would leave the unit's root."""
    return rel.startswith("/") or "\0" in rel or any(p in ("..", ".") or not p for p in rel.split("/")) if rel else False


def names_pid(path):
    """A file that names a process of this machine, and nothing else: it means nothing on another one."""
    try:
        with open(path, "rb") as f:
            text = f.read(33)
    except OSError:
        return False
    return len(text) < 33 and text.strip().isdigit()


def left_out(unit, rel, path, st):
    """Whether something under a unit's root stays where it is, for good: D4's sockets, locks and process files, git's
    links between a worktree and its clone, which are written anew, and what the unit itself excepts."""
    mode = st.st_mode
    if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
        return True
    if rel in unit.get("except", ()):
        return True
    name = rel.rsplit("/", 1)[-1]
    kind = unit["kind"]
    top = "/" not in rel
    if kind == "gitdir":
        if name in ("index.lock", "HEAD.lock", "gc.pid") or name.startswith("fsmonitor--daemon"):
            return True
        return top and (name in ("gitdir", "commondir") or name.endswith(".lock") or name == "locked" and pid_lock(path))
    if kind == "worktree":
        return rel == ".git"
    if kind == "job" and top and (name.startswith("adopt.json") or name.endswith(".lock")):
        return True
    if kind == "tasks" and name == ".lock":
        return True
    if rel.endswith("/.git/index.lock"):
        return True
    return name.endswith(".pid") and stat.S_ISREG(mode) and st.st_size < 33 and names_pid(path)


def pid_lock(path):
    """git's `locked` note written by the engine: "claude session … (pid N start …)"."""
    try:
        with open(path, "rb") as f:
            return b"pid " in f.read(4096)
    except OSError:
        return False


def walk(unit, root, unread=None):
    """{rel: (kind letter, stat or link target)} of what a unit holds under `root` now. A path that goes away while it
    is read is not there; what cannot be looked at is named in `unread`, and refuses for a caller that gives no such list:
    it is not nothing. The root itself is not an entry; for a `file` unit it is the entry "". A tree's root that is a link
    or a file cannot be looked at as one: it is not followed."""
    out = {}

    def closed(rel, e):
        if unread is None:
            raise Refused("%s cannot be looked at: %s" % (at(root, rel), e.strerror or e))
        unread.append(rel)
    if unit["shape"] == "file":
        rels = [""]
    elif unit["shape"] == "files":
        rels = unit["only"]
    else:
        rels = None
    if rels is not None:
        for rel in rels:
            path = at(root, rel)
            try:
                st = os.lstat(path)
                if stat.S_ISLNK(st.st_mode):
                    out[rel] = ("l", os.readlink(path))
                elif stat.S_ISREG(st.st_mode):
                    out[rel] = ("f", st)
                elif stat.S_ISDIR(st.st_mode):
                    out[rel] = ("d", stat.S_IMODE(st.st_mode))
            except ABSENT:
                pass
            except OSError as e:
                closed(rel, e)
        return out
    top = look_at(root)
    todo = [""] if top and top[0] == "d" else []
    if top and not todo:
        closed("", NotADirectoryError(errno.ENOTDIR, "is a link or a file, and no folder"))
    while todo:
        base = todo.pop()
        try:
            listing = os.scandir(at(root, base))
        except ABSENT:
            continue
        except OSError as e:
            closed(base, e)
            continue
        with listing:
            for e in listing:
                rel = base + "/" + e.name if base else e.name
                try:
                    st = e.stat(follow_symlinks=False)
                    if left_out(unit, rel, e.path, st):
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        out[rel] = ("d", stat.S_IMODE(st.st_mode))
                        todo.append(rel)
                    elif stat.S_ISLNK(st.st_mode):
                        out[rel] = ("l", os.readlink(e.path))
                    else:
                        out[rel] = ("f", st)
                except FileNotFoundError:
                    continue
                except OSError as e:
                    closed(rel, e)
    return out


def tells(found, entry):
    """Whether what `walk` found is what `entry` recorded, by the stat alone."""
    kind, what = found
    if not entry or kind != entry[0]:
        return False
    if kind != "f":
        return what == entry[1]
    return (what.st_ino == entry[6] and what.st_size == entry[2] and what.st_mtime_ns == entry[3]
            and stat.S_IMODE(what.st_mode) == entry[1] and what.st_ctime_ns == entry[7])


def unchanged(path, found, entry):
    """Whether what `walk` found at `path` is what `entry` recorded, read where the stat does not say so."""
    if tells(found, entry):
        return True
    if not entry or found[0] != "f" or entry[0] != "f" or found[1].st_size != entry[2] or stat.S_IMODE(found[1].st_mode) != entry[1]:
        return False
    try:
        return file_id(path)[0] == entry[4]
    except OSError:
        return False


def mark(found):
    """What tells that a path still holds the thing `walk` found there, small enough for a step's record."""
    if found is None or found[0] != "f":
        return found and list(found)
    st = found[1]
    return ["f", st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def look_at(path):
    """What `walk` would find at one path."""
    try:
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode):
            return ("l", os.readlink(path))
    except ABSENT:
        return None
    except OSError as e:
        raise Refused("%s cannot be looked at: %s" % (path, e.strerror or e))
    return ("d", stat.S_IMODE(st.st_mode)) if stat.S_ISDIR(st.st_mode) else ("f", st)


# -------------------------------------------------------------------- files

def read_json(path, default=None):
    """What the file says; `default` where there is none. One that is there and tells nothing refuses: what a move knows,
    and what it is to give back, hangs on these."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ABSENT:
        return default
    except (OSError, ValueError) as e:
        raise Refused("%s cannot be read: %s" % (path, e))


def told(path):
    """A record of somebody else's that says a little more: {} where it does not, for whatever reason."""
    try:
        said = read_json(path)
    except Refused:
        said = None
    return said if isinstance(said, dict) else {}


def write_json(path, value):
    """The file whole or as it was: a step of a move is taken up from what is on disk."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    sync_dir(os.path.dirname(path))


def sync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


_clonefile = None
FICLONE = 0x40049409


def clone(src, dst, whole=False):
    """A copy that shares the blocks where the filesystem can (APFS, Btrfs, XFS), else a plain one. `dst` must not
    exist. Mode and times are the caller's. With `whole`, the file as it is at one moment or an OSError: a plain copy
    of a file that is being written may hold half of two versions."""
    global _clonefile
    if sys.platform == "darwin":
        if _clonefile is None:
            import ctypes
            _clonefile = ctypes.CDLL(None, use_errno=True).clonefile
            _clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
        if _clonefile(os.fsencode(src), os.fsencode(dst), 1) == 0:   # CLONE_NOFOLLOW
            return
    with open(src, "rb") as a, open(dst, "xb") as b:
        if sys.platform.startswith("linux"):
            try:
                fcntl.ioctl(b.fileno(), FICLONE, a.fileno())
                return
            except OSError:
                pass
        if whole:
            os.unlink(dst)
            raise OSError(errno.ENOTSUP, "no whole copy of a file being written on this filesystem", dst)
        while True:
            data = a.read(4 << 20)
            if not data:
                return
            b.write(data)


def whole_copies(folder):
    """Whether a file that is being written can be taken as it is at one moment on this disk: see `clone`."""
    if sys.platform == "darwin":
        return True
    try:
        with tempfile.TemporaryFile(dir=folder) as a, tempfile.TemporaryFile(dir=folder) as b:   # they have no name
            a.write(b"x" * 4096)
            a.flush()
            fcntl.ioctl(b.fileno(), FICLONE, a.fileno())
            return True
    except OSError:
        return False


_rename = None


def rename_new(src, dst):
    """A rename that never replaces what is at `dst`: FileExistsError then, however late it came."""
    global _rename
    if _rename is None:
        import ctypes
        lib = ctypes.CDLL(None, use_errno=True)
        try:
            if sys.platform == "darwin":
                f = lib.renamex_np
                f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
                _rename = lambda a, b: f(a, b, 4) and ctypes.get_errno()             # RENAME_EXCL
            else:
                g = lib.renameat2
                g.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
                _rename = lambda a, b: g(-100, a, -100, b, 1) and ctypes.get_errno()   # AT_FDCWD, RENAME_NOREPLACE
        except AttributeError:
            _rename = lambda a, b: errno.EINVAL
    code = _rename(os.fsencode(src), os.fsencode(dst))
    if code in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):   # a filesystem without it
        if os.path.islink(src):
            os.symlink(os.readlink(src), dst)
            os.unlink(src)
        elif os.path.isdir(src):   # replaces an empty folder at most
            os.rename(src, dst)
        else:
            os.link(src, dst)
            os.unlink(src)
    elif code:
        raise OSError(code, os.strerror(code), dst)


def lexists(path):
    return look_at(path) is not None


def nearest(path):
    """The nearest folder above `path` that exists."""
    path = os.path.dirname(path)
    while not os.path.isdir(path):
        up = os.path.dirname(path)
        if up == path:
            break
        path = up
    return path


def remove(path):
    """A file, link or tree of the mover's own making (its stage, what it set aside), gone."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(st.st_mode):
        os.unlink(path)
        return
    os.chmod(path, stat.S_IMODE(st.st_mode) | 0o700)
    with os.scandir(path) as it:
        inside = [e.path for e in it]
    for p in inside:
        remove(p)
    os.rmdir(path)


def state_root():
    return os.environ.get("SMINOS_HOME") or os.environ.get("DAEMON_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "sminos")


def cargo_dir(op):
    if not op or not all(c in "0123456789abcdefABCDEF-" for c in op):
        raise Refused("%r is not a move's id" % (op,))
    return os.path.join(state_root(), "moves", op, "cargo")


def name_of(pid):
    """A process by its pid and its start, "" where that cannot be told: a pid alone may be another's by the time it is used."""
    try:
        if sys.platform.startswith("linux"):   # by the boot and the ticks since; the clock may be set
            with open("/proc/sys/kernel/random/boot_id") as f, open("/proc/%d/stat" % pid, errors="replace") as g:
                return "%d %s %s" % (pid, f.read().strip(), g.read().rpartition(")")[2].split()[19])
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
                               env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout.decode().split()
        return "%d %s" % (pid, " ".join(start)) if start else ""
    except (OSError, IndexError, subprocess.SubprocessError):
        return ""


class Lock:
    """One writer of a move's cargo folder at a time. A connection that was cut may leave its far end waiting on a dead
    socket with the lock held; the next one ends that process, whose every step can be made again."""

    def __init__(self, path, end_holder=False, wait=20.0):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        self.f = open(path, "a+")
        until, asked = time.monotonic() + wait, False
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
            if end_holder and not asked:
                asked = True
                self.f.seek(0)
                held = self.f.read().strip()
                pid = held.partition(" ")[0]
                if pid.isdigit() and int(pid) != os.getpid() and name_of(int(pid)) == held:
                    try:
                        os.kill(int(pid), 15)
                    except OSError:
                        pass
            if time.monotonic() > until:
                self.f.close()
                raise Refused("another step of this move is still at work on its files")
            time.sleep(0.05)
        self.f.seek(0)
        self.f.truncate()
        if end_holder:   # only a connection's far end may be ended this way
            self.f.write(name_of(os.getpid()))
            self.f.flush()

    def close(self):
        self.f.seek(0)
        self.f.truncate()
        self.f.close()

    __enter__ = lambda self: self

    def __exit__(self, *_):
        self.close()
