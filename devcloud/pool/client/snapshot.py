"""The worktree as it is now, as a commit, and the pack of what the coordinator lacks of it.

Nothing of the worktree or its git state changes. `git add -A` runs on a copy of the worktree's index, and what it
writes goes to an object directory of the tool's own that has the repository's as its alternate, so the repository
gains no loose objects either. The copy is made anew each time: it brings the worktree's stat cache with it, so only
what is changed or untracked is read, and nothing carried over from an earlier run can make a file count as tracked that
has been ignored since. It also means that two runs of one worktree share nothing they could disturb.

What goes is the bytes on the disk. Git's own idea of a file can be another: what a filter (git-lfs, a notebook's
cleaner) or a line-end or encoding conversion makes of it, or, for an entry marked assume-unchanged or skip-worktree, what
it was once. No filter program runs here, the marks are cleared in the copy, and what git converted, now or when it was
committed, is hashed again as it is. A repository that has none of this pays with one look at the index.

Each program started costs up to 0.1 s on a loaded Mac, so there are three one after another (`add`, `write-tree`,
`pack-objects`) after three at once (repository.py), and the commit is written here."""

import fcntl
import hashlib
import json
import os
import re
import time
import zlib

from . import index as git_index
from .common import REFUSED, ClientError, cache, size
from .repository import said

GITLINK = b"\x00\x00\xe0\x00"       # mode 160000 as an index holds it
HELD = 24                           # how many commits known to be at the coordinator are remembered
TREES = 4                           # and of how many of them the trees are compared
KEEP_S = 3 * 86400                  # the store starts anew after this,
KEEP_OBJECTS = 6700                 # or with this many objects, git's own measure for collecting
ABANDONED_S = 14 * 86400            # another repository's store unused this long goes, and a submission nobody asked for again
BIG = 20_000_000
LOOKS = 6                           # at a worktree whose files come and go
# A line of an attributes file that can make git's content of a file another than the disk's.
CONVERTS = re.compile(rb"(?m)^[ \t]*[^#\s].*?[ \t](?:text|crlf|ident|eol=|filter=|working-tree-encoding=)")
RULES = ""                          # in the place of a path: which conversion rules the files were last seen under
SYSTEM = ("/etc/gitattributes", "/opt/homebrew/etc/gitattributes", "/usr/local/etc/gitattributes")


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
        try:
            os.utime(self._lock)
            self._tidy()
        except OSError:
            pass
        finally:
            os.close(self._lock)
            self._lock = None

    def _tidy(self):
        """Empties a store that has become old or large, when nobody else uses it. What is lost is the hash of what is
        dirty, once, and that it was sent; so not while a submission waits here to be sent again."""
        def count():
            return 256 * len(os.listdir(self.objects / "17")) if (self.objects / "17").is_dir() else 0
        if time.time() - (self.objects / "info/alternates").stat().st_mtime < KEEP_S and count() < KEEP_OBJECTS:
            return
        import shutil
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        if self.common in self._awaited():
            return
        for path in self.path.iterdir():
            if path.name != "lock" and not path.name.startswith("raw-"):     # those know which files git holds otherwise
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        for other in self.path.parent.iterdir():
            lock = other / "lock"
            if other != self.path and lock.exists() and time.time() - lock.stat().st_mtime > ABANDONED_S:
                shutil.rmtree(other)

    def _awaited(self):
        """The repositories that kept submissions come from (run.py's `keep`)."""
        found = set()
        for record in (self.path.parent / "pending").glob("*.json"):
            try:
                if time.time() - record.stat().st_mtime > ABANDONED_S:
                    record.unlink()
                else:
                    found.add(json.loads(record.read_text())["repository"]["common"])
            except (OSError, ValueError, KeyError):
                pass
        return found

    def write_commit(self, tree, parent, date):
        """The snapshot's commit object, its name made by its content alone: the same worktree gives the same commit."""
        who = f"devcloud <devcloud@localhost> {date} +0000"
        parents = f"parent {parent}\n" if parent else ""
        body = f"tree {tree}\n{parents}author {who}\ncommitter {who}\n\nThe worktree as devcloud run found it\n"
        whole = f"commit {len(body)}\0{body}".encode()
        name = (hashlib.sha1 if len(tree) == 40 else hashlib.sha256)(whole).hexdigest()
        path = self.objects / name[:2] / name[2:]
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            aside = path.with_name(f"tmp_obj_{os.urandom(6).hex()}")
            aside.write_bytes(zlib.compress(whole, 1))
            os.replace(aside, path)
        return name

    def loose(self):
        """The names of the objects that are a file each."""
        return {folder + name for folder in os.listdir(self.objects) if len(folder) == 2
                for name in os.listdir(self.objects / folder)}

    def _held_path(self, url):
        return self.path / f"held-{hashlib.sha256(url.encode()).hexdigest()[:12]}"

    def held(self, url):
        try:
            return self._held_path(url).read_text().split()
        except OSError:
            return []

    def remember(self, url, commits):
        """`commits`, newest first, are what the coordinator at `url` holds."""
        _replace(self._held_path(url), "".join(f"{commit}\n" for commit in list(dict.fromkeys(commits))[:HELD]).encode())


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


def take(repo, store, only=()):
    """The Snapshot of `repo`'s worktree at this moment; of these paths `only`, it is a commit without a history."""
    if not only and os.path.exists(os.path.join(repo.common, "shallow")):
        raise ClientError(REFUSED, "this is a shallow clone, whose commits can't be sent whole. "
                                   "Fetch the rest once with: git fetch --unshallow")
    index = store.path / f"index.{os.getpid()}.{os.urandom(4).hex()}"
    try:
        before, marks = _copy_index(repo, store, index)
        for left in range(LOOKS, 0, -1):
            try:
                _git(repo, store, index, *marks, "add", "-A")
                disk = _as_on_disk(repo, store, index, before)
                break
            except _Failed as error:
                gone = re.search(rb"unable to stat|No such file|does not exist|short read|changed", error.stderr)
                if left == 1 or not gone:   # a file that went away while git looked is one more look's, any other is told
                    raise ClientError(REFUSED, f"git can't take the worktree as it is ({said(error.stderr)}). Remove or "
                                               "ignore what it names") from None
        _refuse_nested(repo, store, index)
        try:
            tree = _git(repo, store, index, "write-tree").decode().strip()
            dirty = tree != repo.tree       # that a filter's file is not what git holds is no edit
            if disk:
                _git(repo, store, index, "update-index", "-z", "--index-info", input=disk)
                tree = _git(repo, store, index, "write-tree").decode().strip()
        except _Failed as error:
            raise ClientError(REFUSED, f"git can't write the worktree as a tree ({said(error.stderr)}). `git fsck` "
                                       "tells what the repository misses") from None
        if only:
            part = store.write_commit(_part(repo, store, index, tree, only), None, repo.date)
            return Snapshot(repo, store, part, part, dirty)
    finally:
        for path in (index, index.with_name(index.name + ".lock")):
            path.unlink(missing_ok=True)
    if tree == repo.tree:
        return Snapshot(repo, store, repo.head, repo.head, False)
    return Snapshot(repo, store, store.write_commit(tree, repo.head, repo.date), repo.head, dirty)


def _part(repo, store, index, tree, only):
    """The tree of these paths of `tree`, and of devenv/, which says how the repository's jobs run."""
    only = [path for path in only if not any(path.startswith(other + "/") for other in only)]
    _git(repo, store, index, "read-tree", "--empty")
    for path in dict.fromkeys([*only, *([] if any(p.split("/")[0] == "devenv" for p in only) else ["devenv"])]):
        entry = _git(repo, store, index, "ls-tree", "-z", tree, "--", path).rstrip(b"\0").partition(b"\t")[0].decode().split()
        if entry and entry[1] == "tree":
            _git(repo, store, index, "read-tree", f"--prefix={path}/", entry[2])
        elif entry:
            _git(repo, store, index, "update-index", "--add", "--cacheinfo", f"{entry[0]},{entry[2]},{path}")
        elif path in only:
            raise ClientError(REFUSED, f"--only {path}: there is nothing here of that name that git doesn't ignore, seen from the checkout's root")
    return _git(repo, store, index, "write-tree").decode().strip()


class _Failed(Exception):
    def __init__(self, stderr):
        super().__init__(said(stderr))
        self.stderr = stderr


def _git(repo, store, index, *args, input=None):
    done = repo.git(*args, input=input, objects=store.objects, index=index)
    if done.returncode:
        raise _Failed(done.stderr)
    return done.stdout


def _copy_index(repo, store, copy):
    """Copies the index and clears its marks; returns it as it was, and what git has to be told for the copy. It keeps its
    time: git takes an entry's stat for the truth only when the file is older than the index, so a copy with a time of
    its own would hide a change made in the second the index was written."""
    try:
        with open(os.path.join(repo.git_dir, "index"), "rb") as f:
            stat, data = os.fstat(f.fileno()), f.read()
    except FileNotFoundError:       # a worktree without one: everything counts as untracked
        return b"", ()
    hashed = len(repo.head) // 2

    def put(data):
        copy.write_bytes(data)
        os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    put(data)
    marks = ()
    try:
        found, apart = git_index.marked(data, hashed)
        if apart:
            _git(repo, store, copy, "-c", "core.fsmonitor=false", "update-index", "--force-write-index")
            found, _ = git_index.marked(data := copy.read_bytes(), hashed)
            put(data)
        if found:
            put(git_index.unmarked(data, found, hashed))
            marks = "-c", "core.fsmonitor=false"        # which may never have told of what was marked
    except (_Failed, ValueError, IndexError) as error:
        raise ClientError(REFUSED, f"this worktree's index can't be read ({error}). `git status` tells what is wrong") from None
    return data, marks


def _as_on_disk(repo, store, index, before):
    """What `git update-index --index-info` takes for the files whose content in the index is not the disk's."""
    data = index.read_bytes() if index.exists() else b""
    fixed = [os.path.join(repo.top, ".gitattributes"), os.path.join(repo.common, "info/attributes"), *SYSTEM,
             os.path.expanduser(repo.config.get("core.attributesfile") or os.path.join(
                 os.environ.get("XDG_CONFIG_HOME") or "~/.config", "git/attributes"))]
    names = git_index.ATTRIBUTES + b"\0"
    entries = git_index.files(data, len(repo.head) // 2) if names in data else None
    inside = [entry for entry in entries or () if os.path.basename(entry[0]) == git_index.ATTRIBUTES]
    # Attributes edited since the last commit: git still holds what the old ones made.
    edited = before.count(names) != data.count(names) or any(entry[4] not in before for entry in inside)
    said_there = b"\n".join(map(_read, [*fixed, *(os.path.join(repo.top, os.fsdecode(entry[0])) for entry in inside)]))
    autocrlf = repo.config.get("core.autocrlf", "true" if "core.autocrlf" in repo.config else "false").lower()
    kept, width = _Hashed(repo, store), 4 + len(repo.head) // 2
    # Neither the index nor a size tells which rules made what git holds. Under other rules than the last time, every file is
    # hashed as it is; those found different stay under watch, since a commit of the new rules changes nothing about them.
    rules = hashlib.sha256(said_there + b"\0" + autocrlf.encode()).hexdigest()
    before_rules, uncommitted = kept.held.get(RULES), edited
    edited = edited or before_rules not in (None, rules)
    if not edited and autocrlf in ("", "false", "no", "off", "0") and not CONVERTS.search(said_there) and not kept.paths():
        kept.save(rules)
        return b""
    entries = entries or git_index.files(data, len(repo.head) // 2)
    if repo.filters and b"filter=" in said_there or b"working-tree-encoding=" in said_there:
        programmed = _programmed(repo, store, index, entries)
    else:
        programmed = set()
    always = programmed | ({entry[0] for entry in entries} if edited else kept.paths())
    # Line ends and `$Id$` only ever lose bytes on their way into git, so there the size tells. An entry has the disk's
    # beside the object's name; the pairs once found the same are not looked up again.
    alike = _read(store.path / "alike")
    alike = {alike[at:at + width] for at in range(0, len(alike), width)}
    rest = [entry for entry in entries if entry[4][36:36 + width] not in alike or entry[0] in always]
    asked = [entry[0] in always and kept.name(entry[0]) or entry[3] for entry in rest]
    sizes, count = _sizes(repo, store, index, asked), len(alike)
    lines, new = [], []
    for (path, mode, here, name, own), there in zip(rest, asked):
        if path in always and kept.name(path) and there in sizes:
            if there != name:
                lines.append((mode, there, path))
        elif path in always or there not in sizes or sizes[there] & 0xFFFFFFFF != here:
            new.append((mode, name, path))
        else:
            alike.add(own[36:36 + width])
    if len(alike) > count:
        _replace(store.path / "alike", b"".join(alike))
    if new:
        hashed = kept.hash(index, [path for _, _, path in new])
        lines += [(mode, there, path) for (mode, name, path), there in zip(new, hashed) if there != name]
    kept.save(rules, None if uncommitted and before_rules == rules else {path for _, _, path in lines} | programmed)
    return b"".join(b"%o %s\t%s\0" % (mode, name.encode(), path) for mode, name, path in lines)


def _sizes(repo, store, index, names):
    """{name: size} of the objects there are. What was edited since the last commit is in the store, a file each that says
    it at its beginning; git is started for the others."""
    loose, found = store.loose(), {}
    for name in names:
        if name in loose:
            try:
                with open(store.objects / name[:2] / name[2:], "rb") as f:
                    found[name] = int(zlib.decompressobj().decompress(f.read(64), 32).split(b"\0")[0].split()[1])
            except (OSError, ValueError, IndexError, zlib.error):
                pass
    asked = [name for name in names if name not in found]
    if asked:
        told = _git(repo, store, index, "cat-file", "--buffer", "--batch-check=%(objectsize)",
                    input="".join(f"{name}\n" for name in asked).encode()).split(b"\n")
        found.update((name, int(size)) for name, size in zip(asked, told) if size.isdigit())
    return found


def _replace(path, data):
    aside = path.with_name(f"{path.name}.{os.urandom(4).hex()}")
    aside.write_bytes(data)
    os.replace(aside, path)


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def _programmed(repo, store, index, entries):
    """The paths that have a filter that is configured, or an encoding."""
    told = _git(repo, store, index, "check-attr", "-z", "--stdin", "filter", "working-tree-encoding",
                input=b"".join(entry[0] + b"\0" for entry in entries)).split(b"\0")
    filters = {os.fsencode(name) for name in repo.filters}
    return {path for path, name, value in zip(told[::3], told[1::3], told[2::3])
            if (value in filters if name == b"filter" else value not in (b"unspecified", b"unset", b"set"))}


class _Hashed:
    """The names of files' own bytes, kept in the store with the files' stat: a checkout can hold gigabytes behind a
    filter, whose size in git says nothing."""

    def __init__(self, repo, store):
        self.repo, self.store = repo, store
        self.path = store.path / f"raw-{hashlib.sha256(os.fsencode(repo.top)).hexdigest()[:12]}"
        self._stats = {}
        try:
            self.held = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.held = {}

    def _stat(self, path):
        try:
            found = os.lstat(os.path.join(self.repo.top, os.fsdecode(path)))
        except OSError:
            return None
        return [found.st_size, found.st_mtime_ns, found.st_ctime_ns, found.st_ino]

    def name(self, path):
        if path not in self._stats:
            self._stats[path] = self._stat(path)
        *stat, name = self.held.get(os.fsdecode(path)) or [None]
        return name if name and stat == self._stats[path] else None

    def paths(self):
        return {os.fsencode(path) for path in self.held if path != RULES}

    def save(self, rules, only=None):
        """With what is `only` still to be looked at beside git's own look."""
        held = {**self.held, RULES: rules} if only is None else {
            RULES: rules, **{path: self.held.get(path, [""]) for path in map(os.fsdecode, only)}}
        if held != self.held:
            self.held = held
            _replace(self.path, json.dumps(held).encode())

    def hash(self, index, paths):
        began = time.time_ns()
        before = [self._stat(path) for path in paths]
        names = _git(self.repo, self.store, index, "hash-object", "-w", "--no-filters", "--stdin-paths",
                     input=b"".join(_quoted(path) + b"\n" for path in paths)).decode().split()
        for path, stat, name in zip(paths, before, names):
            # One written a moment ago can be written again without another time.
            if stat and stat == self._stat(path) and stat[1] < began - 1_000_000_000:
                self.held[os.fsdecode(path)] = [*stat, name]
        _replace(self.path, json.dumps({path: held for path, held in self.held.items()
                                        if os.path.lexists(os.path.join(self.repo.top, path))}).encode())
        return names


def _quoted(path):
    """As git reads one name a line."""
    if b"\n" not in path and not path.startswith(b'"'):
        return path
    return b'"' + path.replace(b"\\", b"\\\\").replace(b'"', b'\\"').replace(b"\n", b"\\n") + b'"'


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
