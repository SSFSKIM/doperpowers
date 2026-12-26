"""Only commits whose entire closure is here get a ref. A ref precedes the record, never the other way round."""

import os
import re
import subprocess
import threading
import time

from .. import wire

STATES, LINES = 100, 5
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def git(repo, *args, data=b""):
    return subprocess.run(["git", "-c", "gc.auto=0", "-c", "core.fsync=committed", *args],
                          cwd=repo, input=data, capture_output=True, check=True,
                          env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")}).stdout


class Sources:
    def __init__(self, root):
        self.root = root / "repos"
        self.root.mkdir(exist_ok=True)
        self.lock = threading.Lock()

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
        with self.lock:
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
                    if pack:
                        git(repo, "index-pack", "--stdin", "--fix-thin", data=pack)
                    if git(repo, "cat-file", "-t", commit).strip() == b"commit":
                        # Check connectivity too: index-pack alone accepts e.g. a commit without its tree.
                        objects = git(repo, "rev-list", "--objects", "--no-object-names",
                                      "--missing=print", commit, "--not", "--all")
                        if not any(line.startswith(b"?") for line in objects.splitlines()):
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
        cuts = ["^" + sha for sha in have if sha in known]
        return git(self.repo(project), "pack-objects", "--stdout", "--revs",
                   data=("\n".join([commit, *cuts]) + "\n").encode())
