"""Only commits whose entire closure is here get a ref. A ref precedes the record, never the other way round.

Every submission brings a pack of its own, completed with the objects it is a difference to, so a day of them holds everything many times over:
`tidy` rolls them up. Now and then the source states that nobody needs any more go, with what only they had. That is done with the project's lock held,
so that nothing can come to lean on what is about to go."""

import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from .. import wire

STATES, LINES = 100, 5
PACKS = 64                                  # more than this many are rolled up
KEPT_S, KEPT_SHORT_S = 7 * 86400, 86400     # how long a source state is kept after its submission, and where the disk is short
SPARE = .15                                 # which it is with less than this part free
WHOLE_S = 6 * 86400                         # at most this often do old ones go, every day where it is short: nothing can be submitted for that minute or three
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


# The coordinator's machine is small, and packs hold pictures and weights: git compares those with each other in memory, a few GB of it. Files over
# the threshold it passes on as they are, in pieces.
SMALL = ("pack.threads=1", "pack.windowMemory=100m", "core.packedGitLimit=128m", "core.bigFileThreshold=8m")
SENDING = 3                                 # packs for machines made at once
FLOOR_GB = 1                                # free on the disk: below it git writes no further pack, in or out


def command(*args, settings=()):
    return dict(args=["git", *(word for setting in ("gc.auto=0", "core.fsync=committed,reference", *SMALL, *settings) for word in ("-c", setting)), *args],
                env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})


def git(repo, *args, data=b""):
    """What it printed."""
    return subprocess.run(**command(*args), input=data, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout


def watched(repo, *args, data, stop, out=subprocess.DEVNULL, settings=()):
    """`git` for what can write much or take long; `data`: bytes, or a file that is read from where it stands. It is ended as
    soon as `stop` gives an exception, which is raised."""
    with tempfile.TemporaryFile() as said, tempfile.TemporaryFile() as given:
        if isinstance(data, bytes):
            given.write(data)
            given.seek(0)
            data = given
        made = subprocess.Popen(**command(*args, settings=settings), cwd=repo, stdin=data, stdout=out, stderr=said, start_new_session=True)
        try:
            while True:
                try:
                    code = made.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    if why := stop():
                        raise why from None
        finally:
            if made.poll() is None:
                begun = unfinished(made.pid)
                os.killpg(made.pid, signal.SIGKILL)         # `repack` has another git at work
                made.wait()
                for path in begun:
                    path.unlink(missing_ok=True)
        if code:
            said.seek(0)
            raise subprocess.CalledProcessError(code, args, stderr=said.read())


def no_room(status):
    return wire.WireError(status, dict(code="no-room", error=(
        "The coordinator's disk has no room for this source. Leave out what the job doesn't read (--only), or have a job make or fetch the large "
        "files, keep them with --out, and read them with --after.")))


def unfinished(pid):
    """The packs this git, or one that it started, has begun to write (Linux alone tells); others go when the coordinator starts."""
    found = []
    try:
        children = pathlib.Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    except OSError:
        children = []
    for child in children:
        found += unfinished(child)
    for fd in pathlib.Path(f"/proc/{pid}/fd").glob("*"):
        try:
            path = pathlib.Path(os.readlink(fd))
        except OSError:
            continue
        if path.name.startswith(("tmp_pack", ".tmp-")) and path.parent.name == "pack":
            found.append(path)
    return found


class Sources:
    def __init__(self, root):
        self.root = root / "repos"
        self.root.mkdir(exist_ok=True)
        self.locks, self.lock, self.sending = {}, threading.Lock(), threading.Semaphore(SENDING)

    def alone(self, repo):
        """One project's submissions one after another; another's don't wait for the hundreds of megabytes of a first one."""
        with self.lock:
            return self.locks.setdefault(repo.name, threading.Lock())

    def repo(self, project):
        return self.root / (wire.digest(project) + ".git")

    def have(self, project):
        repo = self.repo(project)
        if not (repo / "HEAD").exists():
            return []
        return git(repo, "for-each-ref", "--sort=-refname", "--format=%(objectname)",
                   "refs/pool").decode().splitlines()

    @staticmethod
    def ref(commit):
        return f"refs/pool/{time.time_ns()}-{commit}"

    def offer(self, project):
        """Commits held whole, for a clone to find ones of its own among: the newest source states, which only clones on that
        Mac have, the commits these were edited from, and further and further ones of those lines behind them."""
        found = self.have(project)[:STATES]
        parents = list(dict.fromkeys(parent for line in git(self.repo(project), "log", "--no-walk=unsorted", "--stdin", "--format=%P",
                                                            data="\n".join(found).encode()).decode().splitlines()
                                     for parent in line.split())) if found else []
        for parent in parents[:LINES]:
            behind = git(self.repo(project), "rev-list", "--first-parent", parent).decode().split()
            found += [behind[2 ** n] for n in range(len(behind).bit_length()) if 2 ** n < len(behind)]
        return list(dict.fromkeys([*found[:STATES], *parents, *found[STATES:]]))

    def receive(self, project, commit, pack):
        """`pack`: a file, or bytes."""
        if not _SHA.fullmatch(commit):
            raise ValueError("not a git object id")
        repo = self.repo(project)
        with self.alone(repo):
            held = self.have(project)
            if commit in held:          # as new as any other from here on, so that it stays for the job that is about to be recorded
                old = git(repo, "for-each-ref", "--format=%(refname)", "--points-at", commit, "refs/pool").decode().split()
                git(repo, "update-ref", "--stdin", data="".join([f"create {self.ref(commit)} {commit}\n", *(f"delete {ref}\n" for ref in old)]).encode())
                wire.sync_dir(repo / "refs/pool")
                return
            if pack:
                if not (repo / "HEAD").exists():
                    repo.mkdir(exist_ok=True)
                    git(repo, "init", "-q", "--bare",
                        "--object-format=" + ("sha1" if len(commit) == 40 else "sha256"))
                    wire.sync_dir(self.root)
            if (repo / "HEAD").exists():        # without a pack too: it can be a commit behind another source state
                try:
                    if pack:
                        # It adds the objects that the differences are to, which can be many times what came.
                        watched(repo, "index-pack", "--stdin", "--fix-thin", data=pack, stop=lambda: self.full() and no_room(413))
                    if git(repo, "cat-file", "-t", commit).strip() == b"commit":
                        # Check connectivity too: index-pack alone accepts e.g. a commit without its tree.
                        objects = git(repo, "rev-list", "--objects", "--no-object-names",
                                      "--missing=print", commit, "--not", "--all")
                        if not any(line.startswith(b"?") for line in objects.splitlines()):
                            wire.sync_dir(repo / "objects" / "pack")
                            git(repo, "update-ref", self.ref(commit), commit)
                            for directory in ("refs/pool", "refs", "objects", "."):
                                wire.sync_dir(repo / directory)
                            return
                except subprocess.CalledProcessError:
                    pass
        raise wire.WireError(409, dict(code="need-source", error="Send the missing source objects.", have=self.offer(project)))

    def pack(self, project, commit, have, gone=lambda: False):
        """A file, for a machine's first one of a project is the whole of it: a few of those in memory at once were more than there is.
        `gone`: whether nobody waits for it any more. Who waited too long asks again, and one that went on beside its repetition would make that one slower still."""
        known = set(self.have(project))
        if commit not in known:
            raise wire.WireError(410, dict(code="gone", error="The source state is missing."))
        asked = "\n".join([commit, *("^" + sha for sha in have if sha in known)]) + "\n"
        for again in True, False:
            out = tempfile.TemporaryFile(dir=self.root)
            try:
                self._send(self.repo(project), asked.encode(), out, gone)
                out.seek(0)
                return out
            except BaseException as e:
                out.close()
                if not (again and isinstance(e, subprocess.CalledProcessError)):        # a pack it had begun to read was rolled up
                    raise

    def _send(self, repo, asked, out, gone):
        def stop():
            if gone():
                return ConnectionAbortedError("nobody waits for this pack")
            if self.full():
                return no_room(503)
        while not self.sending.acquire(timeout=1):
            if why := stop():
                raise why
        try:
            # What came as a difference goes on as one; to look for more takes longer than it saves.
            watched(repo, "pack-objects", "-q", "--stdout", "--revs", settings=["pack.window=0"], data=asked, out=out, stop=stop)
        finally:
            self.sending.release()

    def full(self):
        """The record of all jobs is on this disk too."""
        return shutil.disk_usage(self.root).free < FLOOR_GB * 1e9

    def short(self):
        """For what can wait: packs rolled up are there twice until it is done."""
        return OSError("the disk is too full to roll up packs") if self.full() else None

    def tidy(self, needed, now=None):
        """Once in a while. `needed`: the commits of the jobs that have not ended; those of jobs submitted since then have new refs."""
        disk, now = shutil.disk_usage(self.root), now or time.time()
        kept, every = (KEPT_S, WHOLE_S) if disk.free > SPARE * disk.total else (KEPT_SHORT_S, 86400)
        for repo in sorted(self.root.glob("*.git")):
            for path, age in *((path, 86400) for path in (repo / "objects/pack").glob("*tmp*")), *((path, 600) for path in (*repo.glob("*.lock"), *repo.glob("refs/pool/*.lock"))):
                if time.time() - path.stat().st_mtime > age:        # of a git that was stopped at it
                    path.unlink()
            try:
                if len(list((repo / "objects/pack").glob("*.pack"))) > PACKS:
                    watched(repo, "repack", "-d", "-q", "--geometric=2", data=b"", stop=self.short)        # it lets go of no object, so it needs nobody to wait
                last = repo / "let-go"              # as old as the last time it was done to the end
                if not last.exists() or now - last.stat().st_mtime > every:
                    self.let_go(repo, needed, now - kept)
                    last.touch()
                    os.utime(last, (now, now))
            except OSError as error:
                print(f"{repo.name}: {error}", file=sys.stderr, flush=True)
            except subprocess.CalledProcessError as error:
                print(f"{repo.name}: {error}: {error.stderr.decode(errors='replace').strip()[-300:]}", file=sys.stderr, flush=True)

    def let_go(self, repo, needed, before):
        """Source states from before that time, the newest and the needed ones excepted, and every object that then belongs to none. The minutes
        this takes go into one new pack of what stays, beside which submissions go on; the lock is held while what came meanwhile is packed too and
        the packs from before are deleted."""
        at, begun = repo / "objects/pack", repo / "letting-go"      # there from before the refs go until the objects have
        with self.alone(repo):
            before_packs, (stay, old) = {path.stem for path in at.glob("*.pack")}, self.staying(repo, needed, before)
        if not old and not begun.exists():
            return
        new = {self.closure(repo, stay, [])}
        with self.alone(repo):
            now, old = self.staying(repo, needed, before)
            if came := [sha for sha in now if sha not in set(stay)]:        # renewed ones among them
                new.add(self.closure(repo, came, stay))
            begun.touch()
            wire.sync_dir(at)
            if old:
                git(repo, "update-ref", "--stdin", data="".join(f"delete {ref}\n" for ref in old).encode())
            git(repo, "pack-refs", "--all")
            for directory in ("refs/pool", "refs", "."):
                wire.sync_dir(repo / directory)
            for name in before_packs - new:
                for path in sorted(at.glob(f"{name}.*"), key=lambda path: path.suffix != ".idx"):       # git looks for the index first
                    path.unlink()
            begun.unlink()

    def staying(self, repo, needed, before):
        """(the commits of the states that stay, the refs of those that go)"""
        refs = [line.split() for line in git(repo, "for-each-ref", "--sort=-refname", "--format=%(refname) %(objectname)", "refs/pool").decode().splitlines()]
        old = {ref for ref, sha in refs[STATES:] if int(ref.split("/")[2].split("-")[0]) < before * 1e9 and sha not in needed}
        return [sha for ref, sha in refs if ref not in old], sorted(old)

    def closure(self, repo, commits, beside):
        """Everything of these commits that is not in those `beside` them, as a pack; its name."""
        asked = "".join([*(f"{sha}\n" for sha in commits), *(f"^{sha}\n" for sha in beside)])
        with tempfile.TemporaryFile() as name:
            watched(repo, "pack-objects", "--revs", "--delta-base-offset", "-q", "objects/pack/pack", data=asked.encode(), out=name, stop=self.short)
            name.seek(0)
            return "pack-" + name.read().decode().split()[-1]
