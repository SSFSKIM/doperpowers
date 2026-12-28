#!/usr/bin/env python3
"""sminos_move_git — a worktree's git side when its session moves
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D5). Runs on Python 3.9, imports nothing of sminos.py.

The files of a worktree and of its own git folder (`<clone>/.git/worktrees/<name>`: HEAD, index, a merge or rebase
under way) travel as cargo. What is here is the rest: which commits and staged blobs the other clone lacks, its
branches, and the two states held against each other.

Nothing here changes the source's clone. `GIT_OPTIONAL_LOCKS=0` keeps `git status` from writing its index.
"""

import hashlib
import os
import re
import subprocess

from sminos_move_wire import ABSENT, Refused, named_here, real

TIMEOUT = 600
HISTORY = {"commit", "tag"}
OID = re.compile(r"\b(?:[0-9a-f]{64}|[0-9a-f]{40})\b")
ZERO = re.compile(r"0+")
# What a git command that changes nothing rewrites in a worktree's own folder: no sign that somebody worked there.
IDLE = ("index", "FETCH_HEAD", "gc.log")
EMPTY = (b"e69de29bb2d1d6434b8b29ae775ad8c2e48c5391", b"473a0f4c3be8a93681a267e3b1e9a7dcda1185436fe141f7749120a303721813")
KEPT = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_EXEC_PATH")


def environment(**more):
    """Where git works comes from the call alone; the person's settings files stay theirs."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in KEPT}
    env.update(GIT_OPTIONAL_LOCKS="0", LC_ALL="C", GIT_TERMINAL_PROMPT="0", **more)
    return env


def command(where, args):
    # Neither a file watcher nor a pager of the person's settings has a part in this.
    return ["git", "-C", where, "-c", "core.fsmonitor=false", "-c", "gc.auto=0", "-c", "maintenance.auto=false"] + args


class Gone(Refused):
    """The checkout git was to work in is no more: an agent at work made a worktree and removed it again."""


def git(where, *args, stdin=None, ok=(0,), env=None):
    """stdout as bytes; Refused with git's last line where it exits otherwise, Gone where there is nothing to work in."""
    if isinstance(stdin, str):
        stdin = stdin.encode()
    try:
        r = subprocess.run(command(where, list(args)), input=stdin, capture_output=True,
                           env=environment(**(env or {})), timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refused("git %s in %s did not end within %d s" % (args[0], where, TIMEOUT))
    if r.returncode not in ok:
        said = r.stderr.decode("utf-8", "replace").strip().splitlines()
        there = any(os.path.lexists(os.path.join(where, name)) for name in (".git", "HEAD"))
        raise (Refused if there else Gone)("git %s failed in %s: %s" % (args[0], where, said[-1] if said else "exit %d" % r.returncode))
    return r.stdout


def text(where, *args, **k):
    return os.fsdecode(git(where, *args, **k)).strip()


def slurp(path, limit=1 << 20):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except ABSENT + (IsADirectoryError,):
        return None
    except OSError as e:
        raise Refused("%s cannot be read: %s" % (path, e.strerror or e))


def locate(folder):
    """{top, gitdir, common, main} of the checkout `folder` is in, read from the files alone; None outside one."""
    path = real(folder)
    while True:
        dot = os.path.join(path, ".git")
        if os.path.isdir(dot):
            return {"top": path, "gitdir": dot, "common": dot, "main": True}
        said = slurp(dot, 4096) if os.path.isfile(dot) else None
        if said and said.startswith("gitdir:"):
            gitdir = real(os.path.join(path, said[7:].strip()))
            common = slurp(os.path.join(gitdir, "commondir"), 4096)
            if common is None:   # a submodule: its files are its parent's cargo
                path = os.path.dirname(path)
                continue
            return {"top": path, "gitdir": gitdir, "main": False,
                    "common": real(os.path.join(gitdir, common.strip()))}
        up = os.path.dirname(path)
        if up == path:
            return None
        path = up


def checkout_of(common):
    """The clone's own folder: where its main checkout is, or the bare repository itself."""
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def worktrees(common):
    """Every registered worktree but the main checkout: [{path, head, branch, locked, gone}]."""
    out, cur = [], None
    for line in os.fsdecode(git(common, "worktree", "list", "--porcelain", "-z")).split("\0"):
        key, _, value = line.partition(" ")
        if key == "worktree":
            cur = {"path": named_here(value), "head": None, "branch": None, "locked": None, "gone": False}
            out.append(cur)
        elif cur is not None and key == "HEAD":
            cur["head"] = value
        elif cur is not None and key == "branch":
            cur["branch"] = value
        elif cur is not None and key == "locked":
            cur["locked"] = value
        elif cur is not None and key == "prunable":
            cur["gone"] = True
    return out[1:]


def admin_of(common, path):
    """The name of the folder under `<clone>/worktrees` that stands for the worktree at `path`, or None."""
    root = os.path.join(common, "worktrees")
    want = os.path.join(real(path), ".git")
    try:
        names = os.listdir(root)
    except ABSENT:
        return None
    for name in names:
        said = slurp(os.path.join(root, name, "gitdir"), 4096)
        if said and real(os.path.join(root, name, said.strip())) == want:
            return name
    return None


def refs(common, *names):
    """{full name: oid} of the refs among `names` that exist."""
    if not names:
        return {}
    out = {}
    for line in os.fsdecode(git(common, "for-each-ref", "--format=%(objectname) %(refname)", *names)).splitlines():
        oid, _, name = line.partition(" ")
        if name in names:   # a pattern also matches what lies beneath it
            out[name] = oid
    return out


# ------------------------------------------------------------ what a worktree is

def branches_of(gitdir):
    """(its own branches, others it was on): the branch HEAD names and the one a rebase or bisect will return to;
    then those its HEAD's own log has seen, which may carry commits only this clone has."""
    own, side = [], []
    head = (slurp(os.path.join(gitdir, "HEAD")) or "").strip()
    if head.startswith("ref: "):
        own.append(head[5:])
    for rel in ("rebase-merge/head-name", "rebase-apply/head-name", "BISECT_START"):
        name = (slurp(os.path.join(gitdir, rel)) or "").strip()
        if name and rel == "BISECT_START" and not OID.fullmatch(name):
            name = "refs/heads/" + name
        if name.startswith("refs/heads/"):
            own.append(name)
    for m in re.finditer(r"\tcheckout: moving from (\S+) to (\S+)$", slurp(os.path.join(gitdir, "logs/HEAD"), 8 << 20) or "", re.M):
        side += ["refs/heads/" + n for n in m.groups() if not OID.fullmatch(n) and not n.startswith("-")]
    own = list(dict.fromkeys(own))
    return own, [n for n in dict.fromkeys(side) if n not in own]


def named_objects(gitdir):
    """Every object the worktree's own folder names: HEAD, its log, what a merge, rebase, pick or bisect keeps."""
    out = set()
    for base, dirs, files in os.walk(gitdir):
        if base == gitdir and "modules" in dirs:
            dirs.remove("modules")   # a submodule's repository has its own objects with it
        for name in files:
            if name == "index" or name.startswith("sharedindex.") or name.endswith(".lock"):
                continue
            path = os.path.join(base, name)
            try:
                if os.path.getsize(path) > 8 << 20:
                    continue
            except OSError:
                continue
            out.update(OID.findall(slurp(path, 8 << 20) or ""))
    return {o for o in out if not ZERO.fullmatch(o)}


def related(common, tips):
    """Whether some of the other clone's tips are history of this one: an equal file may lie in any two."""
    return bool(set(existing(common, tips).values()) & HISTORY)


def existing(common, oids):
    """{oid: type} of those the clone has."""
    oids = sorted(oids)
    if not oids:
        return {}
    said = git(common, "cat-file", "--batch-check=%(objectname) %(objecttype)", stdin="\n".join(oids) + "\n").decode()
    out = {}
    for line in said.splitlines():
        oid, _, kind = line.partition(" ")
        if kind and kind != "missing" and " " not in kind:
            out[oid] = kind
    return out


def staged_blobs(top):
    """The blobs of the index that HEAD's tree does not hold, those of a conflict's sides included."""
    born = subprocess.run(command(top, ["rev-parse", "-q", "--verify", "HEAD^{tree}"]), capture_output=True,
                          env=environment()).returncode == 0
    out = set()
    if born:
        fields = git(top, "diff-index", "--cached", "--raw", "--no-abbrev", "--no-renames", "--ignore-submodules=none",
                     "-z", "HEAD").split(b"\0")
        for row in fields[::2]:   # each followed by its path, which may begin like one
            if row:
                p = row[1:].decode().split(" ")
                if p[1] not in ("160000", "000000"):
                    out.add(p[3])
        listing = git(top, "ls-files", "-u", "-z")
    else:
        listing = git(top, "ls-files", "-s", "-z")
    for line in listing.split(b"\0"):
        if line:
            mode, oid = line.split(b" ")[:2]
            if mode != b"160000":
                out.add(oid.decode())
    return {o for o in out if not ZERO.fullmatch(o)}


def index_digest(top, env=None):
    """What the index says, its flags included, whatever its stat data."""
    said = git(top, "ls-files", "-s", "-v", "-z", env=env)
    if any(b" " + empty + b" " in said for empty in EMPTY):
        # An empty file staged and one only intended to be added read the same but for a flag.
        flags = re.findall(rb"\tflags: ([0-9a-f]+)\n", git(top, "ls-files", "-s", "--debug", "-z", env=env))
        said += b"".join(b"%d\0" % i for i, f in enumerate(flags) if int(f, 16) & 1 << 29)
    return hashlib.sha256(said).hexdigest()


def status(top):
    """`git status --porcelain=v2` as (tracked lines, untracked paths), each sorted."""
    tracked, untracked, fields = [], [], git(top, "status", "--porcelain=v2", "-z", "--untracked-files=all",
                                             "--no-renames", "--ignore-submodules=none").split(b"\0")
    for f in fields:
        line = os.fsdecode(f)
        if line.startswith("? "):
            untracked.append(line[2:])
        elif line and not line.startswith("#"):
            tracked.append(line)
    return sorted(tracked), sorted(untracked)


def held_lock(gitdir):
    """The lock a running git command holds on this worktree's state, or None."""
    for name in ("index.lock", "HEAD.lock"):
        if os.path.exists(os.path.join(gitdir, name)):
            return os.path.join(gitdir, name)
    return None


def upstream(common, branch):
    """What the clone's settings say of a branch: {key: value} of `branch.<name>.*`."""
    name = branch[len("refs/heads/"):]
    out = {}
    said = git(common, "config", "--local", "-z", "--get-regexp", r"^branch\..*\.(remote|merge|rebase|pushremote|description)$", ok=(0, 1))
    for line in os.fsdecode(said).split("\0"):
        key, _, value = line.partition("\n")
        if key.startswith("branch." + name + ".") and "." not in key[len("branch." + name + "."):]:
            out[key.rsplit(".", 1)[1]] = value
    return out


def merge_memory(gitdir):
    """The folders of the clone's `rr-cache` a conflict under way refers to (rerere)."""
    said = slurp(os.path.join(gitdir, "MERGE_RR"), 8 << 20) or ""
    return sorted({m.group(1) for m in re.finditer(r"(?:^|\0)([0-9a-f]{40,64})(?:\.\d+)?\t", said)})


# -------------------------------------------------------------------- objects

def named(common):
    """Every object a ref of the clone names."""
    said = git(common, "for-each-ref", "--format=%(objectname)").decode().split()
    head = subprocess.run(command(common, ["rev-parse", "-q", "--verify", "HEAD"]), capture_output=True, env=environment())
    return set(said) | set(head.stdout.decode().split())


def tips(common, theirs):
    """What the clone's refs name, and what of `theirs`, the other clone's, it has with all behind them: a clone that is
    only newer names none the other knows. Where that is nothing, the first commits, which tell one repository from
    another. A shallow clone promises nothing behind them."""
    if os.path.exists(os.path.join(common, "shallow")):
        return []
    ours = named(common)
    has = {o for o, kind in existing(common, set(theirs) - ours).items() if kind in HISTORY}
    if has and not whole(common, has):
        has = set()
    if not has and not ours & set(theirs):
        has = set(git(common, "rev-list", "--max-parents=0", "--all").decode().split())
    return sorted(ours | has)


def missing_list(wants, haves):
    return "\n".join(sorted(wants) + ["^" + h for h in sorted(haves)]) + "\n"


def lacking(common, wants, haves):
    """How many bytes, as they lie here, of what `wants` need and `haves` do not reach."""
    said = git(common, "rev-list", "--objects", "--disk-usage", "--stdin", stdin=missing_list(wants, haves)).decode()
    return int(said.strip() or 0)


def severed(common, wants, haves):
    """Commits to be sent whose history this clone does not have (a shallow one), or []."""
    edge = set((slurp(os.path.join(common, "shallow"), 8 << 20) or "").split())
    if not edge:
        return []
    commits = [o for o, kind in existing(common, wants).items() if kind in ("commit", "tag")]
    going = set(git(common, "rev-list", "--stdin", stdin=missing_list(commits, haves)).decode().split()) if commits else set()
    return sorted(edge & going)


def pack(common, wants, haves):
    """A process whose stdout is the pack of what `wants` need beyond `haves`, deltas against those included."""
    p = subprocess.Popen(command(common, ["pack-objects", "--revs", "--thin", "--stdout", "--delta-base-offset", "-q"]),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment())
    p.stdin.write(missing_list(wants, haves).encode())
    p.stdin.close()
    return p


def take_pack(common, op):
    """A process that takes a pack on stdin into the clone. Its `.keep` file holds the pack against a repack for as
    long as no ref names what is in it."""
    return subprocess.Popen(command(common, ["index-pack", "--stdin", "--fix-thin", "--keep=sminos move " + op]),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment())


def drop_keeps(common, op):
    root = os.path.join(common, "objects", "pack")
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        if name.endswith(".keep") and (slurp(os.path.join(root, name), 4096) or "").strip() == "sminos move " + op:
            os.unlink(os.path.join(root, name))


def occupied(common, but=None):
    """{branch: worktree} of the branches some checkout of the clone is on, or will go back to when its rebase or
    bisect ends. `but`: a worktree's own folder, passed over."""
    spots = [(common, checkout_of(common))] if os.path.basename(common) == ".git" else []   # a bare one is on none
    root = os.path.join(common, "worktrees")
    for name in os.listdir(root) if os.path.isdir(root) else []:
        said = slurp(os.path.join(root, name, "gitdir"), 4096)
        if said:
            spots.append((os.path.join(root, name), os.path.dirname(real(os.path.join(root, name, said.strip())))))
    out = {}
    for gitdir, top in spots:
        if but is None or real(gitdir) != real(but):
            for branch in branches_of(gitdir)[0]:
                out.setdefault(branch, top)
    return out


def is_only_behind(common, branch, have, oid):
    """Whether the clone's `branch`, at `have`, can go forward to `oid`. A name that stands for another branch cannot:
    that one would be moved, whoever has it checked out."""
    return is_ancestor(common, have, oid) and not git(common, "symbolic-ref", "-q", branch, ok=(0, 1))


def is_ancestor(common, old, new):
    return subprocess.run(command(common, ["merge-base", "--is-ancestor", old, new]), capture_output=True,
                          env=environment()).returncode == 0


def whole(common, wants):
    """Whether everything `wants` need is in the clone."""
    r = subprocess.run(command(common, ["rev-list", "--objects", "--quiet", "--stdin"]),
                       input=("\n".join(sorted(wants)) + "\n--not\n--all\n").encode(),
                       capture_output=True, env=environment(), timeout=TIMEOUT)
    return r.returncode == 0


class Blobs:
    """Contents out of a clone's object store, asked by blob id."""

    def __init__(self, common):
        self.common = common
        self.p = self.check = None

    def start(self, how):
        return subprocess.Popen(command(self.common, ["cat-file", how]), stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=environment())

    def sizes(self, oids):
        """{oid: size} of the blobs among `oids` that are here."""
        out = {}
        self.check = self.check or self.start("--batch-check")
        for i in range(0, len(oids), 400):   # as many as a pipe holds, so neither side waits on the other
            some = oids[i:i + 400]
            self.check.stdin.write(("\n".join(some) + "\n").encode())
            self.check.stdin.flush()
            for _ in some:
                p = self.check.stdout.readline().decode().split()
                if len(p) == 3 and p[1] == "blob":
                    out[p[0]] = int(p[2])
        return out

    def write(self, oid, f):
        """A large blob, straight into the file."""
        r = subprocess.run(command(self.common, ["cat-file", "blob", oid]), stdout=f, stderr=subprocess.PIPE, env=environment())
        if r.returncode:
            raise Refused("git could not read %s in %s" % (oid[:9], self.common))

    def read(self, oid):
        self.p = self.p or self.start("--batch")
        self.p.stdin.write(oid.encode() + b"\n")
        self.p.stdin.flush()
        head = self.p.stdout.readline().split()
        if len(head) != 3 or head[1] != b"blob":
            return None
        data = self.p.stdout.read(int(head[2]))
        self.p.stdout.read(1)
        return data

    def close(self):
        for p in (self.p, self.check):
            if p is not None:
                p.stdin.close()
                p.stdout.close()
                p.wait()
        self.p = self.check = None


# ------------------------------------------------------------------ settings

def setting(common, key):
    said = git(common, "config", "--local", "-z", "--get", key, ok=(0, 1))
    return os.fsdecode(said).split("\0")[0] if said else None


def remote_name(machine):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", machine).strip("-.") or "machine"


def add_remote(common, name, url):
    """The other machine's clone as a remote of this one. Whatever stands under that name already is left as it is:
    returns what the remote's url then is. Not fetched by `fetch --all`: that machine may be asleep."""
    name = remote_name(name)
    had = setting(common, "remote.%s.url" % name)
    if had is not None:
        return had
    for key, value in (("url", url), ("fetch", "+refs/heads/*:refs/remotes/%s/*" % name), ("tagOpt", "--no-tags"),
                       ("skipFetchAll", "true")):
        git(common, "config", "--local", "remote.%s.%s" % (name, key), value)
    return url


def refresh(top, gitdir=None, came=False):
    """The index's stat data made this machine's, so that `git status` need not read every file again. `came`: it is of
    the other machine. A file that is changed keeps the stat it had there, and where the session was here before, that
    may be this very file's: changed in the second it was staged, git would take it for unchanged. An index older than
    all its files makes git look into each, and mark those."""
    env, more = {"GIT_DIR": gitdir, "GIT_WORK_TREE": top} if gitdir else {}, []
    if came:
        os.utime(os.path.join(gitdir, "index"), (1, 1))
        more = ["--force-write-index"]
    git(top, "update-index", "-q", *more, "--refresh", ok=(0, 1), env=env)


def ignored(top, paths):
    """Of `paths` in a worktree, those git ignores. A tracked file is not one, whatever pattern it matches."""
    if not paths:
        return set()
    said = git(top, "check-ignore", "-z", "--stdin", stdin="\0".join(paths).encode("utf-8", "surrogateescape") + b"\0", ok=(0, 1))
    return {os.fsdecode(p) for p in said.split(b"\0") if p}
