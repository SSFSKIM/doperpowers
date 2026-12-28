"""Only commits whose entire closure is here get a ref. A ref precedes the record, never the other way round.

Every submission brings a pack of its own, completed with the objects it is a difference to, so a day of them holds everything many times over:
`tidy` rolls them up. Source states nobody needs any more lose their refs there, and what only they had goes a while later."""

import os
import re
import shutil
import subprocess
import sys
import threading
import time

from .. import wire

STATES, LINES = 100, 5
PACKS = 64                                  # more than this many are rolled up
KEPT_S, KEPT_SHORT_S = 7 * 86400, 86400     # how long a source state is kept after its submission, and where the disk is short
SPARE = .15                                 # which it is with less than this part free
WHOLE_S = 86400                             # at most this often is everything packed again, to let go of what no state has
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def git(repo, *args, data=b"", aside=False):
    """`aside`: work that takes minutes, beside a coordinator that must answer: on what processor time is left, in little memory."""
    small = ["-c", "pack.threads=1", "-c", "pack.windowMemory=100m", "-c", "core.packedGitLimit=256m"] if aside else []
    return subprocess.run([*(["nice", "-n", "19"] if aside else []), "git", "-c", "gc.auto=0", "-c", "core.fsync=committed", *small, *args],
                          cwd=repo, input=data, capture_output=True, check=True,
                          env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")}).stdout


class Sources:
    def __init__(self, root):
        self.root = root / "repos"
        self.root.mkdir(exist_ok=True)
        self.locks, self.lock = {}, threading.Lock()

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
        if not _SHA.fullmatch(commit):
            raise ValueError("not a git object id")
        repo = self.repo(project)
        with self.alone(repo):
            held = self.have(project)
            if commit in held:
                return
            if pack:
                if not (repo / "HEAD").exists():
                    repo.mkdir(exist_ok=True)
                    git(repo, "init", "-q", "--bare",
                        "--object-format=" + ("sha1" if len(commit) == 40 else "sha256"))
                    wire.sync_dir(self.root)
            if (repo / "HEAD").exists():        # without a pack too: it can be a commit behind another source state
                try:
                    came = set()
                    if pack:
                        name = git(repo, "index-pack", "--stdin", "--fix-thin", data=pack).decode().split()[-1]
                        came = {line.split()[1] for line in git(repo, "show-index", data=(repo / f"objects/pack/pack-{name}.idx").read_bytes()).splitlines()}
                    if git(repo, "cat-file", "-t", commit).strip() == b"commit":
                        # Check connectivity too: index-pack alone accepts e.g. a commit without its tree.
                        objects = git(repo, "rev-list", "--objects", "--no-object-names",
                                      "--missing=print", commit, "--not", "--all").splitlines()
                        # What is here but neither came now nor belongs to a state that is kept may be on its way out (`tidy`).
                        if came.issuperset(objects):
                            wire.sync_dir(repo / "objects" / "pack")
                            git(repo, "update-ref", f"refs/pool/{time.time_ns()}-{commit}", commit)
                            for directory in ("refs/pool", "refs", "objects", "."):
                                wire.sync_dir(repo / directory)
                            return
                except subprocess.CalledProcessError:
                    pass
        raise wire.WireError(409, dict(code="need-source", error="Send the missing source objects.", have=self.offer(project)))

    def pack(self, project, commit, have):
        known = set(self.have(project))
        if commit not in known:
            raise wire.WireError(410, dict(code="gone", error="The source state is missing."))
        asked = "\n".join([commit, *("^" + sha for sha in have if sha in known)]) + "\n"
        try:
            return git(self.repo(project), "pack-objects", "--stdout", "--revs", data=asked.encode())
        except subprocess.CalledProcessError:       # a pack it had begun to read was rolled up
            return git(self.repo(project), "pack-objects", "--stdout", "--revs", data=asked.encode())

    def tidy(self, needed, now=None):
        """Once in a while. `needed`: the commits of jobs that have not ended."""
        disk = shutil.disk_usage(self.root)
        before = (now or time.time()) - (KEPT_S if disk.free > SPARE * disk.total else KEPT_SHORT_S)
        for repo in sorted(self.root.glob("*.git")):
            try:
                self._tidy(repo, needed, before)
            except subprocess.CalledProcessError as error:
                print(f"{repo.name}: {error}: {error.stderr.decode(errors='replace').strip()[-300:]}", file=sys.stderr, flush=True)

    def _tidy(self, repo, needed, before):
        dropped = repo / "dropped"              # there while objects may be here that no state has; as old as the last look for them
        with self.alone(repo):
            refs = git(repo, "for-each-ref", "--sort=-refname", "--format=%(refname) %(objectname)", "refs/pool").decode().splitlines()
            old = [ref for ref, sha in map(str.split, refs[STATES:]) if int(ref.split("/")[2].split("-")[0]) < before * 1e9 and sha not in needed]
            if old:
                git(repo, "update-ref", "--stdin", data="".join(f"delete {ref}\n" for ref in old).encode())
                if not dropped.exists():
                    dropped.touch()
                    os.utime(dropped, (0, 0))
            if len(refs) > STATES:
                git(repo, "pack-refs", "--all")
        packs = len(list((repo / "objects/pack").glob("*.pack")))
        if dropped.exists() and time.time() - dropped.stat().st_mtime > WHOLE_S:
            dropped.touch()
            git(repo, "repack", "-d", "-q", "--cruft", "--cruft-expiration=1.day.ago", aside=True)
            if not list((repo / "objects/pack").glob("*.mtimes")):      # nothing waits for its day any more
                with self.alone(repo):
                    dropped.unlink()
        elif packs > PACKS:
            git(repo, "repack", "-d", "-q", "--geometric=2", aside=True)
