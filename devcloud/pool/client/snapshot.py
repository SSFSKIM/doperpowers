"""The worktree as it is now, as a commit, and the pack of what the coordinator lacks of it.

Nothing of the worktree or its git state changes. `git add -A` runs on a copy of the worktree's index, and what it
writes goes to an object directory of the tool's own that has the repository's as its alternate, so the repository
gains no loose objects either. The copy is made anew each time: it brings the worktree's stat cache with it, so only
what is changed or untracked is read, and nothing carried over from an earlier run can make a file count as tracked that
has been ignored since. It also means that two runs of one worktree share nothing they could disturb.

Each program started costs up to 0.1 s on a loaded Mac, so there are three one after another (`add`, `write-tree`,
`pack-objects`) after three at once (repository.py), and the commit is written here."""

import fcntl
import hashlib
import os
import re
import time
import zlib

from .common import REFUSED, ClientError, cache, size
from .repository import said

GITLINK = b"\x00\x00\xe0\x00"       # mode 160000 as an index holds it
HELD = 24                           # how many commits known to be at the coordinator are remembered
TREES = 4                           # and of how many of them the trees are compared
KEEP_S = 3 * 86400                  # the store starts anew after this,
KEEP_OBJECTS = 6700                 # or with this many objects, git's own measure for collecting
ABANDONED_S = 14 * 86400            # another repository's store unused this long goes
BIG = 20_000_000
LOOKS = 6                           # at a worktree whose files come and go


class Store:
    """The tool's objects for one repository and what the coordinator is known to hold of it, in the user's cache. Used
    under a shared lock; emptied only by who gets it alone."""

    def __init__(self, common, root=None):
        name = re.sub(r"[^\w.-]", "_", os.path.basename(os.path.dirname(common)) or "repository")
        self.path = (root or cache()) / f"{name}-{hashlib.sha256(common.encode()).hexdigest()[:12]}"
        self.objects = self.path / "objects"
        self.common = common
        self._lock = None

    def __enter__(self):
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._lock = os.open(self.path / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self._lock, fcntl.LOCK_SH)
        alternates = self.objects / "info/alternates"
        if not alternates.exists():
            alternates.parent.mkdir(parents=True, exist_ok=True)
            aside = alternates.with_name(f"alternates.{os.urandom(4).hex()}")
            aside.write_text(os.path.join(self.common, "objects") + "\n")
            os.replace(aside, alternates)
        return self

    def __exit__(self, *exc):
        os.utime(self._lock)
        try:
            self._tidy()
        except OSError:
            pass
        finally:
            os.close(self._lock)
            self._lock = None

    def _tidy(self):
        """Empties a store that has become old or large, when nobody else uses it. What is lost is the hash of what is
        dirty, once, and that it was sent."""
        def count():
            return 256 * len(os.listdir(self.objects / "17")) if (self.objects / "17").is_dir() else 0
        if time.time() - (self.objects / "info/alternates").stat().st_mtime < KEEP_S and count() < KEEP_OBJECTS:
            return
        import shutil
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        for path in self.path.iterdir():
            if path.name != "lock":
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        for other in self.path.parent.iterdir():
            lock = other / "lock"
            if other != self.path and lock.exists() and time.time() - lock.stat().st_mtime > ABANDONED_S:
                shutil.rmtree(other)

    def write_commit(self, tree, parent, date):
        """The snapshot's commit object, its name made by its content alone: the same worktree gives the same commit."""
        who = f"devcloud <devcloud@localhost> {date} +0000"
        body = f"tree {tree}\nparent {parent}\nauthor {who}\ncommitter {who}\n\nThe worktree as devcloud run found it\n"
        whole = f"commit {len(body)}\0{body}".encode()
        name = (hashlib.sha1 if len(parent) == 40 else hashlib.sha256)(whole).hexdigest()
        path = self.objects / name[:2] / name[2:]
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            aside = path.with_name(f"tmp_obj_{os.urandom(6).hex()}")
            aside.write_bytes(zlib.compress(whole, 1))
            os.replace(aside, path)
        return name

    def _held_path(self, url):
        return self.path / f"held-{hashlib.sha256(url.encode()).hexdigest()[:12]}"

    def held(self, url):
        try:
            return self._held_path(url).read_text().split()
        except OSError:
            return []

    def remember(self, url, commits):
        """`commits`, newest first, are what the coordinator at `url` holds."""
        path = self._held_path(url)
        aside = path.with_name(f"{path.name}.{os.urandom(4).hex()}")
        aside.write_text("\n".join(list(dict.fromkeys(commits))[:HELD]) + "\n")
        os.replace(aside, path)


class Snapshot:
    """A commit whose tree is the worktree as it was, with HEAD as its parent; HEAD itself where nothing differs."""

    def __init__(self, repo, store, commit, base, dirty):
        self.repo, self.store, self.commit, self.base, self.dirty = repo, store, commit, base, dirty
        self.known = []         # the commits the last pack was made against

    def pack(self, held):
        """A file with the pack of everything of the snapshot that `held` commits don't bring, empty when they do or when
        `held` is None, which asks what is held. Those that are not in this clone are left out of `self.known`."""
        path = self.store.path / f"pack.{os.urandom(4).hex()}"
        out, self.known = open(path, "w+b"), held or []
        path.unlink()
        if self.commit is None or held is None or self.commit in held:
            return out
        for known in (held, None):
            if known is None:
                known = self.present(held)
            # git leaves out what HEAD's history has by itself. An earlier snapshot is on no such line, so the newest
            # ones' trees are named too, else what is still uncommitted since then would go again.
            asked = "".join(f"{line}\n" for line in (self.commit, *(f"^{commit}" for commit in known),
                                                     *(f"^{commit}^{{tree}}" for commit in known[:TREES])))
            done = self.repo.git("pack-objects", "--revs", "--thin", "--stdout", "--delta-base-offset", "-q",
                                 input=asked.encode(), stdout=out, objects=self.store.objects)
            out.seek(0)
            if not done.returncode:
                self.known = known
                return out
            out.truncate()
        raise ClientError(REFUSED, f"the source can't be packed ({said(done.stderr)}). `git fsck` tells what the "
                                   "repository misses")

    def present(self, commits):
        done = self.repo.git("cat-file", "--batch-check", input="".join(f"{c}\n" for c in commits).encode(),
                             objects=self.store.objects)
        return [line.split()[0] for line in done.stdout.decode().splitlines() if line.split()[1:2] == ["commit"]]


def take(repo, store):
    """The Snapshot of `repo`'s worktree at this moment."""
    if os.path.exists(os.path.join(repo.common, "shallow")):
        raise ClientError(REFUSED, "this is a shallow clone, whose commits can't be sent whole. "
                                   "Fetch the rest once with: git fetch --unshallow")
    index = store.path / f"index.{os.getpid()}.{os.urandom(4).hex()}"
    try:
        _copy_index(os.path.join(repo.git_dir, "index"), index)
        for left in range(LOOKS, 0, -1):
            done = repo.git("add", "-A", objects=store.objects, index=index)
            if not done.returncode:
                break
            gone = re.search(rb"unable to stat|No such file|does not exist|short read|changed", done.stderr)
            if left == 1 or not gone:   # a file that went away while git looked is one more look's, any other is told
                raise ClientError(REFUSED, f"git can't take the worktree as it is ({said(done.stderr)}). Remove or "
                                           "ignore what it names")
        _refuse_nested(repo, store, index)
        done = repo.git("write-tree", objects=store.objects, index=index)
        if done.returncode:
            raise ClientError(REFUSED, f"git can't write the worktree as a tree ({said(done.stderr)}). `git fsck` "
                                       "tells what the repository misses")
        tree = done.stdout.decode().strip()
    finally:
        for path in (index, index.with_name(index.name + ".lock")):
            path.unlink(missing_ok=True)
    if tree == repo.tree:
        return Snapshot(repo, store, repo.head, repo.head, False)
    return Snapshot(repo, store, store.write_commit(tree, repo.head, repo.date), repo.head, True)


def _copy_index(path, copy):
    """The index with its time: git takes an entry's stat for the truth only when the file is older than the index, so a
    copy with a time of its own would hide a change made in the second the index was written."""
    try:
        with open(path, "rb") as f, open(copy, "wb") as to:
            stat = os.fstat(f.fileno())
            to.write(f.read())
    except FileNotFoundError:       # a worktree without one: everything counts as untracked
        copy.unlink(missing_ok=True)
        return
    os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def _refuse_nested(repo, store, index):
    """A repository inside the worktree would travel as its commit's name and arrive as an empty directory."""
    if GITLINK not in index.read_bytes():       # so that git is asked only where there may be one
        return
    listed = repo.git("ls-files", "-s", "-z", objects=store.objects, index=index).stdout.decode(errors="replace")
    paths = [entry.partition("\t")[2] for entry in listed.split("\0") if entry.startswith("160000 ")]
    if not paths:
        return
    names = ", ".join(paths[:3]) + (f" and {len(paths) - 3} more" if len(paths) > 3 else "")
    if os.path.exists(os.path.join(repo.top, ".gitmodules")):
        raise ClientError(REFUSED, f"this repository has submodules ({names}), which a job's source can't carry yet. Run it "
                                   "on a machine by hand: devcloud machines, then devcloud ssh <machine>")
    exclude = os.path.join(repo.common, "info/exclude")
    raise ClientError(REFUSED, f"{names} is a git repository inside this worktree, which a job's source can't carry. If the "
                               f"job doesn't need it, have it ignored: echo '/{paths[0]}' >> '{exclude}'")


def weight(pack):
    """The pack's size, and the sentence for one that takes a while."""
    count = os.fstat(pack.fileno()).st_size
    return count, (f"sending {size(count)} of source, which is not there yet (what a job doesn't need belongs into "
                   ".gitignore)" if count > BIG else "")
