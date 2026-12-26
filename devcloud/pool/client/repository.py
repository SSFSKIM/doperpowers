"""The repository a command stands in, and git run in it. Apart from the rest because it loads little: git reads while the
other modules load."""

import os
import subprocess

from .common import REFUSED, ClientError, project_of

# What a git hook or alias puts into the environment to select a repository, and would select it for us too: one
# repository's files would go under another's name and ignore rules.
SELECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
           "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_IMPLICIT_WORK_TREE",
           "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_ATTR_SOURCE")
# A split index would put its other half into the repository, a hook would run at every write of the copy, and in a sparse
# checkout git leaves alone what is outside of it.
QUIET = ("-c", "core.splitIndex=false", "-c", "index.sparse=false", "-c", "core.sparseCheckout=false",
         "-c", "core.hooksPath=/dev/null",
         "-c", "core.safecrlf=false", "-c", "advice.addEmbeddedRepo=false")
# Of the configuration: the origin, and what makes a file's content in git another than on the disk.
ASKED = r"^(remote\.origin\.url|core\.(autocrlf|attributesfile)|filter\..*\.(clean|process))$"


def environment():
    """The caller's, without a repository selected in it: git finds the one it stands in."""
    return {**{name: value for name, value in os.environ.items() if name not in SELECTS}, "LC_ALL": "C",
            "GIT_NO_REPLACE_OBJECTS": "1"}


def said(stderr):
    """git's own words, the first line that names a failure."""
    lines = [line.strip() for line in stderr.decode(errors="replace").splitlines() if line.strip()]
    named = [line for line in lines if line.startswith(("error:", "fatal:"))]
    return (named or lines or ["git said nothing"])[0]


class Reading:
    """What is read about the repository, begun when made: three questions to git, at once."""

    def __init__(self, cwd=None):
        self._asked = [subprocess.Popen(["git", *words], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, env=environment())
                       for words in (["rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir",
                                      "--git-common-dir", "--show-prefix"],
                                     ["-c", "log.showSignature=false", "log", "-1", "--format=%H%n%T%n%ct", "HEAD"],
                                     ["config", "-z", "--get-regexp", ASKED])]

    def done(self):
        (where, where_err), (head, head_err), (config, _) = (asked.communicate() for asked in self._asked)
        if self._asked[0].returncode:
            raise ClientError(REFUSED, f"no git worktree here ({said(where_err)}). A job runs a worktree's files: "
                                       "change into one first")
        if self._asked[1].returncode:
            raise ClientError(REFUSED, f"HEAD can't be read ({said(head_err)}). Commit something first: a job's source "
                                       "is a commit on top of HEAD")
        return Repository(where, head, config)


class Repository:
    plain = ()

    def __init__(self, where, head, config):
        paths = where.decode(errors="surrogateescape").split("\n")
        self.top, self.git_dir, self.common = paths[:3]
        self.cwd = paths[3].rstrip("/")
        self.head, self.tree, self.date = head.decode().split()
        self.worktree = os.path.basename(self.top)
        held = [entry.partition("\n")[::2] for entry in config.decode(errors="surrogateescape").split("\0") if entry]
        self.config = dict(held)        # the last of a name is the one in force
        self.filters = {name[7:].rpartition(".")[0] for name in self.config if name.startswith("filter.")}
        # A filter's program would take its time and write into the repository; git starts it whenever it writes an index.
        self.plain = [word for name in sorted(self.filters) for end in ("clean=", "process=", "required=false")
                      for word in ("-c", f"filter.{name}.{end}")]
        self.project = project_of(self.config.get("remote.origin.url", ""))

    @classmethod
    def again(cls, record):
        """The repository a submission was made in, for a command that takes it up."""
        repo = cls.__new__(cls)
        repo.top, repo.git_dir, repo.common = record["top"], record["git_dir"], record["common"]
        if not os.path.isdir(repo.top) or not os.path.isdir(repo.git_dir):      # the worktree is gone, its objects aren't
            repo.top = repo.git_dir = repo.common
        return repo

    def record(self):
        return {"top": self.top, "git_dir": self.git_dir, "common": self.common}

    def git(self, *args, input=None, stdout=subprocess.PIPE, objects=None, index=None):
        env = {**environment(), "GIT_DIR": self.git_dir, "GIT_WORK_TREE": self.top}
        if objects:
            env["GIT_OBJECT_DIRECTORY"] = str(objects)
        if index:
            env["GIT_INDEX_FILE"] = str(index)
        return subprocess.run(["git", *QUIET, *self.plain, *args], cwd=self.top, env=env, stdout=stdout, stderr=subprocess.PIPE,
                              **({"input": input} if input is not None else {"stdin": subprocess.DEVNULL}))
