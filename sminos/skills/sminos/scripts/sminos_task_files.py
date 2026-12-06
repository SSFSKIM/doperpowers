"""The Task Board's files: copies beside the store, `$SMINOS_HOME/tasks/files/<sha256>.<ext>` (child B7 of
docs/doperpowers/specs/2026-11-27-task-board-design.md, D3; its execution document
docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md, §29 and Y1 to Y7, Y19). The tasks' module
(sminos_tasks) calls this one; this one reads nothing of the store but what its caller hands it.

A file is one of seven kinds, read from its bytes' signature and never from a name or what a caller says, within
its kind's bound. Its copy is named by the SHA-256 of its bytes and its kind's extension, mode 0600 in a directory of
0700, and is never changed after: equal bytes are kept once, and a name cannot collide or leave the directory.

    kind_of(head) -> kind | None                  # §29's table, over the first HEAD bytes
    read_source(f, what) -> (kind, bytes)         # held to the kind and its bound as it is read, never past bound + 1
    checked_name(name) -> name                    # Y5, else Refused (2)
    is_record(r) -> bool                          # a record's shape: its id, name, kind and size of their forms
    copy(data, kind) -> Copy                      # the bytes under a temporary name in the directory, no lock held
    publish(copies, held=False)                   # under the store's lock: each made its final name, or the equal
                                                  # copy held there made young again (Y6)
    stage(kind, data) -> {id, kind, bytes}        # copy and publish, of bytes read_source gave: `sminos task
                                                  # stage`, a terminal's --attach
    find(id) -> (kind, size) | None               # what the door reads of a named file, under the store's lock
    read_file(id) -> bytes | None                 # `sminos task file`: a file's bytes, else a linked copy's
    sweep(named, now) -> [problem]                # the hourly duty's second step (Y7)

Linked copies (child B9, docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md, §48, N8, N9, N26): the
copy of a file a body or an agent's comment links by its path, `tasks/files/<sha256>.linked` whatever its kind, so no
sminos of before B9 takes it for a file (an older sweep keeps every name it does not match). Its kind is read from
its bytes at each read (linked_kind): one of the seven, else text, else other; an image and a video keep their
bounds, text and other LINKED_MAX. It is copied as a file is, published on its own (publish_linked, which never
raises, so a copy that cannot be kept costs its link alone), read beneath descriptors and swept against the `links`
lists alone, as a file is against the `files` lists.

    linked_kind(data) -> kind, linked_bound(kind) -> int, is_link_record(r) -> bool
    copy(data, kind, linked=True), publish_linked(copy) -> bool, find_linked(id) -> (kind, size) | None

The lock. A copy is made with no lock held (it can take seconds; the store's lock is a leaf held briefly); its
publish, and the sweep, take the store's lock (`tasks/.lock`), each a step that writes no state and makes no store.
The sweep decides and unlinks under that lock, against what the store's file says while it holds it, so it meets a
copy before its publish (a temporary file, young) or after (its final name, made young), never between; a removal
is decided against what is written, never against a change not yet written.

Beneath descriptors (Y19). Every reach into the directory, to copy, to publish, to read and to sweep, opens the
tasks' directory, then `files` beneath it as a directory without following a link, then works beneath that
descriptor without following one: no path is resolved twice, so a directory swapped for a link between a check and
an open changes nothing that is read, written or unlinked.
"""

import datetime
import errno
import hashlib
import os
import re
import secrets
import stat
import time

import sminos

KINDS = ("image/png", "image/jpeg", "image/gif", "image/webp", "video/quicktime", "video/mp4", "video/webm")
TEXT, OTHER = "text/plain", "application/octet-stream"
LINKED_KINDS = KINDS + (TEXT, OTHER)
EXTENSION = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
             "video/quicktime": "mov", "video/mp4": "mp4", "video/webm": "webm"}
IMAGE_MAX = 16 * 2 ** 20
VIDEO_MAX = 64 * 2 ** 20
LINKED_MAX = 16 * 2 ** 20         # a linked copy of text or of another kind; an image and a video keep their bounds
FILES_MAX_BYTES = 2 * 2 ** 30     # the directory together: a backstop checked when a copy is made, not a quota
TASK_FILES_MAX = 20
ACT_FILES_MAX = 8
FILE_NAME_MAX = 100
UNNAMED_KEPT = 86400              # a copy no task names, and a temporary file, are removed once this old
HEAD = 64                         # the bytes a kind is read from
IMAGE_BRANDS = (b"avif", b"avis", b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1")
TEMP = ".tmp-"
LOCK_WAIT = 10.0
EXIT_FAIL, EXIT_USAGE, EXIT_REFUSED, EXIT_BUSY = 1, 2, 3, 75     # the tasks' module's

FILE_ID = re.compile(r"[0-9a-f]{64}")
STORED = re.compile(r"([0-9a-f]{64})\.(png|jpg|gif|webp|mov|mp4|webm|linked)")
LINKED = "linked"                 # a linked copy's extension
NAME_BAD = re.compile("[/\\\\\x00-\x1f\x7f-\x9f\ud800-\udfff]")
PATH_BAD = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
PATH_MAX = 1024
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")   # the store's time
TAKES = "PNG, JPEG, GIF, WebP; MP4, MOV, WebM"


class Refused(Exception):
    """A command's refusal: its exit code and what it says (the tasks' module's own, sminos_tasks.Refused)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _seam(point):
    """A point a test can stand between two moves at (`opened`, `copied`, `publishing`, `published`, `sweep`);
    nothing here."""


def kind_of(head):
    """The kind §29's table reads from a file's first bytes, or None for none of the seven."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and len(head) >= 12:
        brand = head[8:12]
        if brand == b"qt  ":
            return "video/quicktime"
        return None if brand in IMAGE_BRANDS else "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head[:HEAD]:
        return "video/webm"
    return None


def bound_of(kind):
    return IMAGE_MAX if kind.startswith("image/") else VIDEO_MAX


def linked_kind(data):
    """A linked copy's kind, from its bytes (N8): one of the seven by its signature; else text where the whole
    decodes as UTF-8 and holds no NUL byte; else other."""
    kind = kind_of(data[:HEAD])
    if kind is not None:
        return kind
    if b"\x00" in data:
        return OTHER
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return OTHER
    return TEXT


def linked_bound(kind):
    return bound_of(kind) if kind in KINDS else LINKED_MAX


def bound_words(kind):
    """What a copy's bound is, as a line says it: "64 MB, the most for a video"."""
    what = "an image" if kind.startswith("image/") else "a video" if kind.startswith("video/") else "a linked file"
    return "%d MB, the most for %s" % (linked_bound(kind) // 2 ** 20, what)


def stored_name(fid, kind):
    return "%s.%s" % (fid, EXTENSION[kind])


def linked_name(fid):
    return "%s.%s" % (fid, LINKED)


def size_words(n):
    """A size as a person reads it: bytes below a KB, KB below a MB, MB with one decimal below ten."""
    if n < 1024:
        return "%d bytes" % n
    if n < 2 ** 20:
        return "%d KB" % round(n / 1024)
    mb = n / 2 ** 20
    return ("%.1f MB" % mb) if mb < 10 else ("%d MB" % round(mb))


def _read_upto(f, n):
    out = b""
    while len(out) < n:
        got = f.read(n - len(out))
        if not got:
            break
        out += got
    return out


def read_source(f, what):
    """(kind, bytes) of a binary source: its first HEAD bytes read for the kind, then the rest up to the kind's
    bound and one byte, so a file past its bound is refused without being read whole. Refused (2) for bytes that
    are none of the kinds, or past the bound; the message names which."""
    head = _read_upto(f, HEAD)
    kind = kind_of(head)
    if kind is None:
        raise Refused(EXIT_USAGE, "%s is no image or video the board takes (%s)" % (what, TAKES))
    bound = bound_of(kind)
    data = head + _read_upto(f, bound + 1 - len(head))
    if len(data) > bound:
        raise Refused(EXIT_USAGE, "%s is larger than %d MB, the most for %s" % (
            what, bound // 2 ** 20, "an image" if kind.startswith("image/") else "a video"))
    return kind, data


def checked_name(name):
    """A file's name (Y5): 1 to FILE_NAME_MAX characters, no `/` or `\\`, no control character, no lone surrogate
    (an argument's undecodable byte reads as one), not `.` or `..`."""
    if not isinstance(name, str) or not 1 <= len(name) <= FILE_NAME_MAX or name in (".", "..") \
            or NAME_BAD.search(name):
        raise Refused(EXIT_USAGE, "a file's name is 1 to %d characters, with no / or \\ or control character, and "
                                  "not . or ..: %r" % (FILE_NAME_MAX, name))
    return name


def is_record(r):
    """A file's record of its forms (§29): an id of 64 lower-case hex, a name Y5 takes, one of the kinds, a size
    that is an integer of 0 or more. Its shape alone: whether the store holds the file is find's."""
    if not isinstance(r, dict):
        return False
    try:
        checked_name(r.get("name"))
    except Refused:
        return False
    return (isinstance(r.get("id"), str) and FILE_ID.fullmatch(r["id"]) is not None and r.get("kind") in KINDS
            and type(r.get("bytes")) is int and r["bytes"] >= 0)


def is_link_record(r):
    """A linked copy's record of its forms (§48): a path of 1 to PATH_MAX characters with no control character and
    no lone surrogate, an id of 64 lower-case hex, one of the nine kinds, a size that is an integer of 0 or more, and
    a time in the store's form the calendar has. Its shape alone: whether the store holds the copy is find_linked's."""
    if not isinstance(r, dict):
        return False
    p = r.get("path")
    return (isinstance(p, str) and 1 <= len(p) <= PATH_MAX and not PATH_BAD.search(p)
            and isinstance(r.get("id"), str) and FILE_ID.fullmatch(r["id"]) is not None
            and r.get("kind") in LINKED_KINDS and type(r.get("bytes")) is int and r["bytes"] >= 0
            and stamp_reads(r.get("at")))


def stamp_reads(ts):
    """Whether `ts` is a time in the store's form that the calendar has (datetime's parse, which takes no February
    31 and no second past 59)."""
    if not (isinstance(ts, str) and STAMP.fullmatch(ts)):
        return False
    try:
        datetime.datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return False
    return True


# ------------------------------------------------------------ the directory, beneath descriptors


def tasks_dir():
    return os.path.join(sminos.root(), "tasks")


def files_dir():
    return os.path.join(tasks_dir(), "files")


def _open_files(create):
    """A descriptor of tasks/files, opened beneath tasks/ without following a link; None where it is not there and
    `create` is false. An OSError for anything else (a link, no directory)."""
    d = tasks_dir()
    if create:
        os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        tfd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    except FileNotFoundError:
        if create:
            raise
        return None
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        try:
            ffd = os.open("files", flags, dir_fd=tfd)
        except FileNotFoundError:
            if not create:
                return None
            try:
                os.mkdir("files", 0o700, dir_fd=tfd)
            except FileExistsError:
                pass
            ffd = os.open("files", flags, dir_fd=tfd)
    finally:
        os.close(tfd)
    if create and stat.S_IMODE(os.fstat(ffd).st_mode) != 0o700:
        os.fchmod(ffd, 0o700)
    return ffd


def _lstat(name, ffd):
    try:
        return os.stat(name, dir_fd=ffd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _held(ffd):
    """The bytes the directory holds: its regular files, temporary ones among them."""
    n = 0
    for name in os.listdir(ffd):
        st = _lstat(name, ffd)
        if st is not None and stat.S_ISREG(st.st_mode):
            n += st.st_size
    return n


def _open_held(fid, kind, ffd):
    """A descriptor of the file stored for `fid` as `kind`, where it is held: a regular file, opened without
    following a link, whose bytes' signature is its extension's kind, within its bound. False where nothing stands
    at its name; None where what stands there is not held."""
    try:
        fd = os.open(stored_name(fid, kind), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=ffd)
    except FileNotFoundError:
        return False
    except OSError:
        return None     # a link, or what cannot be opened
    st = os.fstat(fd)
    if stat.S_ISREG(st.st_mode) and st.st_size <= bound_of(kind) and kind_of(os.pread(fd, HEAD, 0)) == kind:
        return fd
    os.close(fd)
    return None


def _open_stored(fid, ffd):
    """(descriptor, kind) of the file stored for `fid` where it is held (_open_held), under the first of the kinds'
    names that anything stands at; None where there is no such file."""
    for kind in KINDS:
        fd = _open_held(fid, kind, ffd)
        if fd is False:
            continue
        return None if fd is None else (fd, kind)
    return None


def find(fid):
    """(kind, size) of the file stored for `fid`, read beneath descriptors from the copy itself; None where none
    is held, or what stands at its name is no regular file of its kind within its bound. The door calls it under
    the store's lock, in the act's own step (Y12)."""
    try:
        ffd = _open_files(False)
    except OSError:
        return None
    if ffd is None:
        return None
    try:
        _seam("opened")
        got = _open_stored(fid, ffd)
        if got is None:
            return None
        fd, kind = got
        try:
            return kind, os.fstat(fd).st_size
        finally:
            os.close(fd)
    finally:
        os.close(ffd)


def _open_linked(fid, ffd):
    """A descriptor of `<fid>.linked` where a regular file stands there, opened without following a link; None for
    anything else."""
    try:
        fd = os.open(linked_name(fid), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=ffd)
    except OSError:
        return None
    if stat.S_ISREG(os.fstat(fd).st_mode):
        return fd
    os.close(fd)
    return None


def _read_linked(fd):
    """(kind, bytes) of a linked copy's descriptor, read to its kind's bound and one byte; None past the bound."""
    with os.fdopen(fd, "rb") as f:
        head = _read_upto(f, HEAD)
        bound = linked_bound(kind_of(head) or OTHER)
        data = head + _read_upto(f, bound + 1 - len(head))
    return (linked_kind(data), data) if len(data) <= bound else None


def find_linked(fid):
    """(kind, size) of the linked copy stored for `fid`, read beneath descriptors from the copy itself: a regular
    file within its kind's bound; None where none is held."""
    try:
        ffd = _open_files(False)
    except OSError:
        return None
    if ffd is None:
        return None
    try:
        _seam("opened")
        fd = _open_linked(fid, ffd)
        got = _read_linked(fd) if fd is not None else None
        return None if got is None else (got[0], len(got[1]))
    finally:
        os.close(ffd)


def read_file(fid):
    """The bytes of the file stored for `fid`, read beneath descriptors (Y19), or None as find answers; where no file
    of the seven names is held, the bytes of the linked copy `<fid>.linked` within its kind's bound (B9)."""
    try:
        ffd = _open_files(False)
    except OSError:
        return None
    if ffd is None:
        return None
    try:
        _seam("opened")
        got = _open_stored(fid, ffd)
        if got is None:
            fd = _open_linked(fid, ffd)
            linked = _read_linked(fd) if fd is not None else None
            return None if linked is None else linked[1]
        fd, kind = got
        with os.fdopen(fd, "rb") as f:
            data = _read_upto(f, bound_of(kind) + 1)
        return data if len(data) <= bound_of(kind) and kind_of(data[:HEAD]) == kind else None
    finally:
        os.close(ffd)


# ------------------------------------------------------------ a copy, and its publish


class Copy:
    """Bytes written under a temporary name in the directory, not yet published: their id, kind and size."""

    def __init__(self, fid, kind, size, tmp, linked=False):
        self.id, self.kind, self.bytes, self.tmp, self.linked = fid, kind, size, tmp, linked
        self.published = False
        self.created = False      # a linked copy's publish put it under its name, rather than making one young

    @property
    def name(self):
        return linked_name(self.id) if self.linked else stored_name(self.id, self.kind)

    def record(self, name):
        return {"id": self.id, "name": name, "kind": self.kind, "bytes": self.bytes}

    def discard(self):
        """Its temporary file gone, where it was not published (a refusal after the copy); else nothing."""
        if self.published:
            return
        try:
            ffd = _open_files(False)
            if ffd is not None:
                try:
                    os.unlink(self.tmp, dir_fd=ffd)
                finally:
                    os.close(ffd)
        except OSError:
            pass    # left for the sweep, a day later
        self.published = True


def copy(data, kind, linked=False):
    """The bytes under a temporary name beneath the directory, synced, mode 0600; no lock held. Refused (3) where
    the directory's files with these would pass FILES_MAX_BYTES (bytes the directory already holds under their name
    are never refused: they add nothing). An OSError where the copy cannot be written. `linked`: a linked copy,
    whose name is `<id>.linked` whatever its kind."""
    fid = hashlib.sha256(data).hexdigest()
    ffd = _open_files(True)
    try:
        st = _lstat(linked_name(fid) if linked else stored_name(fid, kind), ffd)
        if not (st is not None and stat.S_ISREG(st.st_mode) and st.st_size == len(data)):
            held = _held(ffd)
            if held + len(data) > FILES_MAX_BYTES:
                raise Refused(EXIT_REFUSED, "the board's files are full: they hold %d bytes (%s) of %s, and this "
                                            "is %s" % (held, size_words(held), size_words(FILES_MAX_BYTES),
                                                       size_words(len(data))))
        tmp = TEMP + secrets.token_hex(8)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=ffd)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=ffd)
            except OSError:
                pass
            raise
    finally:
        os.close(ffd)
    return Copy(fid, kind, len(data), tmp, linked)


def locked(fn, wait=None):
    """fn() under the store's lock (tasks/.lock), made where there is none; Refused (EXIT_BUSY, the board's busy
    exit, as a step of the store's says it) where it is not had in `wait` seconds (LOCK_WAIT)."""
    wait = LOCK_WAIT if wait is None else wait
    lock = os.path.join(tasks_dir(), ".lock")
    os.makedirs(tasks_dir(), mode=0o700, exist_ok=True)
    try:
        with sminos.flocked(lock, lock_until=time.time() + wait):
            return fn()
    except sminos.LockBusy:
        raise Refused(EXIT_BUSY, "the store's lock (%s) was not had in %g s" % (lock, wait)) from None


def publish(copies, held=False):
    """Each copy made its final name under the store's lock: where a copy stands at it that the door reads as held
    (a regular file whose head is its kind's signature, within its bound) and of the new copy's size, that one is
    made young (its modification time now) and the temporary one unlinked; else the temporary file is renamed to
    it, so a link, a directory, or a copy of another size or of no kind standing there is replaced and the door
    finds the file held after. Content is not compared: the name is the bytes' SHA-256, and hashing the standing
    copy under the lock would read up to 64 MiB. `held`: the caller holds the lock already (a step of the store's that
    names them, sminos_tasks)."""
    if not held:
        return locked(lambda: publish(copies, held=True))
    todo = [c for c in copies if not c.published]
    if not todo:
        return
    ffd = _open_files(True)
    try:
        _seam("publishing")
        for c in todo:
            fd = _open_held(c.id, c.kind, ffd)
            if fd and os.fstat(fd).st_size == c.bytes:
                try:
                    os.utime(fd)
                finally:
                    os.close(fd)
                os.unlink(c.tmp, dir_fd=ffd)
            else:
                if fd:
                    os.close(fd)
                os.rename(c.tmp, c.name, src_dir_fd=ffd, dst_dir_fd=ffd)
            c.published = True
    finally:
        os.close(ffd)


def publish_linked(c):
    """A linked copy put under its name, `<id>.linked`, under the store's lock, which its caller holds (N26): where a
    regular file of the copy's size within its kind's bound stands there, it is made young and the temporary file
    unlinked; else the temporary file is renamed to it. True where the copy then stands under its name; False for
    anything it meets (a directory at the name, a rename refused, the disk full), its temporary file removed where it
    can be. It raises nothing, and looks at no other name: equal bytes held as an attached file do not stand in."""
    if c.published:
        return False
    try:
        ffd = _open_files(True)
    except OSError:
        c.discard()
        return False
    try:
        _seam("publishing")
        st = _lstat(c.name, ffd)
        if (st is not None and stat.S_ISREG(st.st_mode) and st.st_size == c.bytes
                and st.st_size <= linked_bound(c.kind)):
            fd = os.open(c.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=ffd)
            try:
                os.utime(fd)
            finally:
                os.close(fd)
            os.unlink(c.tmp, dir_fd=ffd)
        else:
            os.rename(c.tmp, c.name, src_dir_fd=ffd, dst_dir_fd=ffd)
            c.created = True
        c.published = True
        return True
    except OSError:
        try:
            os.unlink(c.tmp, dir_fd=ffd)
        except OSError:
            pass
        c.published = True      # nothing left of it to discard
        return False
    finally:
        os.close(ffd)


def unpublish_created(copies):
    """The linked copies this attempt put under their names (`created`), removed again: a step that failed for want
    of room is made once more without them (N26). One that was only made young stays. Raises nothing."""
    try:
        ffd = _open_files(False)
    except OSError:
        return
    if ffd is None:
        return
    try:
        for c in copies:
            if c.created:
                try:
                    os.unlink(c.name, dir_fd=ffd)
                except OSError:
                    pass
                c.created = False
    finally:
        os.close(ffd)


def stage(kind, data):
    """`sminos task stage`'s copy, of the bytes read_source gave: copied, and published under the lock. {id, kind,
    bytes}. Its caller reads the source, so that a source not read (exit 2) is never confused with a store not
    written (an OSError, exit 1), a store full (Refused 3) or its lock not had (Refused, EXIT_BUSY)."""
    c = copy(data, kind)
    try:
        _seam("copied")
        publish([c])
    finally:
        c.discard()
    _seam("published")
    return {"id": c.id, "kind": c.kind, "bytes": c.bytes}


# ------------------------------------------------------------ the sweep


def sweep(named, now):
    """The hourly duty's second step (Y7), under the store's lock: `named()`, called holding it, gives the ids the
    store names as it is written, two sets: those its `files` lists name and those its `links` lists name (B9); it
    raises Refused where the store cannot be read or is newer, and nothing is removed. Then each stored file whose id
    the first set does not hold, each linked copy whose id the second does not hold, and each temporary file, more
    than UNNAMED_KEPT old by its modification time against `now`, is unlinked beneath the directory's descriptor. It writes no state and makes
    no store; where there is no tasks' directory nothing is made at all. A lock not had is left to the next hour.
    The problems, one line each."""
    if not os.path.isdir(tasks_dir()):
        return []
    problems = []

    def run():
        try:
            ids, linked = named()
        except Refused as e:
            problems.append("the files are not swept: %s" % e.message)
            return
        try:
            ffd = _open_files(False)
        except OSError as e:
            problems.append("the files are not swept: %s" % e)
            return
        if ffd is None:
            return
        try:
            _seam("sweep")
            for name in os.listdir(ffd):
                m = STORED.fullmatch(name)
                kept = (linked if m.group(2) == LINKED else ids) if m else ()
                if not (m and m.group(1) not in kept or name.startswith(TEMP)):
                    continue
                st = _lstat(name, ffd)
                if st is None or now - st.st_mtime <= UNNAMED_KEPT:
                    continue
                try:
                    os.unlink(name, dir_fd=ffd)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    problems.append("a file is not removed (%s): %s" % (name, os.strerror(e.errno or errno.EIO)))
        finally:
            os.close(ffd)
        _seam("swept")
    try:
        locked(run)
    except Refused as e:
        if e.code != EXIT_BUSY:
            raise
        return []
    return problems
