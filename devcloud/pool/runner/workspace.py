"""Source states and the directories they are worked on in.

A project's objects lie in one bare repository. A workspace is a checkout of its own, `ws/<id>/<repository's name>/`, brought
to a source state through an index that jobs never see (`ws/<id>/.index/`), so that whatever a job did to its files or to git
there, tracked and untracked files become exactly the state's and only changed files are written: ignored files, the build
tree, stay and stay valid."""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time

from .. import wire
from . import record

FRESH_ENOUGH_S = 1800    # a free workspace of another worktree is left to it this long before it is taken over
GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


held_open = []       # descriptors that the commands below inherit: the store's lock, so that a runner that follows a killed one
#                      begins when the last git or cp of that one is done, and never beside it


class Refused(Exception):
    """The attempt cannot be launched here. `job_fault`: nowhere else either."""

    def __init__(self, why, job_fault=False):
        super().__init__(why)
        self.why, self.job_fault = why, job_fault


class Stopped(Exception):
    """The attempt was refused by someone else while it was prepared."""


def run(argv, stopped, data=None, **more):
    """A command's output. `stopped` is an Event that ends it early."""
    with tempfile.TemporaryFile() as given:
        given.write(data or b"")
        given.seek(0)
        process = subprocess.Popen(argv, stdin=given, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=held_open, **more)
    while True:
        try:
            out, err = process.communicate(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if stopped.is_set():
                process.kill()
                process.communicate()
                raise Stopped() from None
    if process.returncode:
        said = err.decode(errors="replace").strip().splitlines()
        raise subprocess.CalledProcessError(process.returncode, argv, out, "\n".join(said[-3:]))
    return out


def git(at, *args, stopped, data=None, tree=None):
    place = ["--git-dir", str(at)] + (["--work-tree", str(tree)] if tree else [])
    return run(["git", *place, *args], stopped, data, env=GIT_ENV, cwd=tree or at)


def below(path):
    """`path` as one below the checkout, normalised, or None."""
    clean = os.path.normpath(path or ".")
    return None if clean.startswith(("/", "..")) else clean


# --- source -------------------------------------------------------------------

class Repos:
    """One bare repository per project. `refs/pool/<commit>` stands for a commit whose every object is there."""

    def __init__(self, base):
        self.base, self.locks, self.guard = base, {}, threading.Lock()

    def path(self, project):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", project) or ".." in project:
            raise Refused(f"{project!r} is no project's name", job_fault=True)
        return self.base / f"{project}.git"

    def lock(self, project):
        with self.guard:
            return self.locks.setdefault(project, threading.Lock())

    def has(self, repo, commit, stopped):
        try:
            git(repo, "rev-parse", "--verify", "--quiet", f"refs/pool/{commit}", stopped=stopped)
            return True
        except subprocess.CalledProcessError:
            return False

    def ensure(self, project, commit, fetch, stopped):
        """The repository, once it holds `commit`; `fetch(have)` gets a pack of what is missing."""
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            raise Refused(f"{commit!r} is no commit", job_fault=True)
        repo = self.path(project)
        if (repo / "HEAD").exists() and self.has(repo, commit, stopped):
            return repo           # without the lock, which may be held for as long as the coordinator is away
        with self.lock(project):
            if not (repo / "HEAD").exists():
                shutil.rmtree(repo, ignore_errors=True)
                repo.parent.mkdir(parents=True, exist_ok=True)
                run(["git", "init", "-q", "--bare", "--template=", str(repo)], stopped, env=GIT_ENV)
            if self.has(repo, commit, stopped):
                return repo
            have = git(repo, "for-each-ref", "--sort=-committerdate", "--count=100", "--format=%(objectname)", "refs/pool",
                       stopped=stopped).decode().split()
            pack = fetch(have)
            if int.from_bytes(pack[8:12], "big"):
                git(repo, "index-pack", "--stdin", "--fix-thin", stopped=stopped, data=pack)
            git(repo, "rev-list", "--objects", "--quiet", commit, "--not", "--all", stopped=stopped)
            git(repo, "update-ref", f"refs/pool/{commit}", commit, stopped=stopped)
        return repo

    def tidy(self, stopped):
        for repo in self.base.glob("*/*.git"):
            if len(list(repo.glob("objects/pack/*.pack"))) > 40:
                with self.lock(f"{repo.parent.name}/{repo.name[:-4]}"):
                    git(repo, "repack", "-d", "-q", "--geometric=2", stopped=stopped)
                    git(repo, "pack-refs", "--all", stopped=stopped)


# --- workspaces ----------------------------------------------------------------

class Workspace:
    def __init__(self, at, state):
        self.at, self.state, self.holder = at, state, None

    @property
    def id(self):
        return self.at.name

    @property
    def tree(self):
        return self.at / self.state["project"].rpartition("/")[2]

    def save(self, **changes):
        self.state = {**self.state, **changes}
        wire.write_durably(self.at / ".ws.json", self.state)

    def empty(self):
        for path in (self.tree, self.at / ".index", self.at / ".prepared"):
            subprocess.run(["chmod", "-R", "u+rwX", str(path)], capture_output=True)
            shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)


class Workspaces:
    """Every method that chooses or lets go is called under the runner's lock."""

    def __init__(self, base):
        self.base, self.all, self.reserved = base, {}, set()
        base.mkdir(parents=True, exist_ok=True)
        for at in base.iterdir():
            state = record.read(at / ".ws.json")
            if state and not at.name.startswith("."):
                self.all[at.name] = Workspace(at, state)

    def listing(self):
        return [{"id": w.id, "busy": w.holder is not None, **{k: w.state[k] for k in ("project", "worktree", "commit", "job", "attempt")}}
                for w in self.all.values()]

    def choose(self, grant, holder, now, short):
        """(the workspace, held for `holder`, or None: a new one is to be made)."""
        asked = grant["submission"]
        free = [w for w in self.all.values() if w.holder is None and w.state["project"] == asked["project"]]
        mine = [w for w in free if (w.state["job"], w.state["attempt"]) == (grant["job"], grant["attempt"])]
        if mine:
            chosen = mine[0]       # a runner before this one had begun to prepare it
        elif asked.get("in") is not None:
            left = [w for w in self.all.values() if w.state["project"] == asked["project"] and w.state["job"] == asked["in"]]
            if not left:
                raise Refused(f"the workspace that job {asked['in']} left is gone or another job has used it since", job_fault=True)
            chosen = max(left, key=lambda w: w.state["attempt"])
            if chosen.holder is not None:
                raise Refused(f"the workspace that job {asked['in']} left is in use")
        elif grant.get("workspace"):
            chosen = next((w for w in free if w.id == grant["workspace"]), None)
            if not chosen:
                raise Refused(f"the workspace {grant['workspace']} it was to use is {'in use' if grant['workspace'] in self.all else 'gone'}")
        else:
            free = sorted((w for w in free if w.id not in self.reserved), key=lambda w: -w.state["used"])
            old = [w for w in reversed(free) if short or now - w.state["used"] > FRESH_ENOUGH_S]
            chosen = next((w for w in free if w.state["worktree"] == asked["worktree"]), None) or (old[0] if old else None)
        if chosen:
            chosen.holder = holder
        return chosen

    def make(self, grant, holder, now):
        counter = self.base / ".last"
        n = max([int(counter.read_text()) if counter.exists() else 0,
                 *(int(i[2:]) for i in self.all if i[2:].isdigit())]) + 1
        wire.write_durably(counter, str(n))       # an id is never used twice: a reservation may still name it
        at = self.base / f"ws{n}"
        at.mkdir()
        w = Workspace(at, {"project": grant["submission"]["project"], "worktree": grant["submission"]["worktree"],
                           "commit": None, "job": None, "attempt": None, "used": now})
        w.save()
        w.holder = holder
        self.all[w.id] = w
        return w

    def idle(self):
        """Those that may go, the least recently used first."""
        return sorted((w for w in self.all.values() if w.holder is None and w.id not in self.reserved), key=lambda w: w.state["used"])

    def drop(self, w):
        """Forgets the workspace; the directory returned is to be deleted."""
        del self.all[w.id]
        gone = self.base / f".gone-{w.id}"
        os.rename(w.at, gone)
        return gone


def bring(w, repo, commit, base, stopped):
    """The workspace's tracked and untracked files become exactly `commit`'s."""
    index = w.at / ".index"
    w.tree.mkdir(exist_ok=True)
    if not (index / "HEAD").exists():
        shutil.rmtree(index, ignore_errors=True)
        run(["git", "init", "-q", "--bare", "--template=", str(index)], stopped, env=GIT_ENV)
    (index / "objects/info").mkdir(exist_ok=True)
    (index / "objects/info/alternates").write_text(f"{repo}/objects\n")
    (index / "index.lock").unlink(missing_ok=True)
    git(index, "read-tree", "--reset", "-u", commit, stopped=stopped, tree=w.tree)
    try:
        git(index, "clean", "-ffdq", stopped=stopped, tree=w.tree)
    except subprocess.CalledProcessError:         # directories a job made read-only
        run(["chmod", "-R", "u+rwX", str(w.tree)], stopped)
        git(index, "clean", "-ffdq", stopped=stopped, tree=w.tree)
    own_git(w.tree / ".git", repo, index / "index", commit, base, stopped)


def own_git(at, repo, index, commit, base, stopped):
    """A repository of the job's own, made anew each time: HEAD is the commit the worktree was at, the index the source
    state, the objects the project's."""
    if at.is_symlink() or at.is_file():
        at.unlink()
    shutil.rmtree(at, ignore_errors=True)
    for name in ("objects/info", "objects/pack", "refs/heads", "refs/tags", "info"):
        (at / name).mkdir(parents=True)
    (at / "objects/info/alternates").write_text(f"{repo}/objects\n")
    (at / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = false\n")
    if base != commit:
        try:
            git(repo, "cat-file", "-e", f"{base}^{{commit}}", stopped=stopped)
        except subprocess.CalledProcessError:
            base = commit
    (at / "HEAD").write_text(f"{base}\n")
    shutil.copy2(index, at / "index")


# --- what a repository says for itself ------------------------------------------

def parse_toml(text):
    """TOML, or before Python 3.11 the part of it that pool.toml needs: names with a string or an array of strings."""
    try:
        import tomllib
        return tomllib.loads(text)
    except ImportError:
        pass
    pattern = re.compile(r"""\s*(?:(?P<skip>\#[^\n]*)|(?P<mark>[\[\],=])|(?P<text>"(?:[^"\\\n]|\\.)*"|'[^'\n]*')|(?P<name>[A-Za-z0-9_-]+))""")
    tokens, at = [], 0
    text = text.rstrip()
    while at < len(text):
        m = pattern.match(text, at)
        if not m:
            raise ValueError(f"not understood: {text[at:at + 40].strip()!r}")
        if m.lastgroup != "skip":
            tokens.append((m.lastgroup, m[m.lastgroup]))
        at = m.end()

    def value(token):
        return json.loads(token) if token[0] == '"' else token[1:-1]
    found, i = {}, 0
    kinds = [k for k, _ in tokens] + ["end"] * 3
    words = [t for _, t in tokens] + [""] * 3
    while i < len(tokens):
        if kinds[i] != "name" or words[i + 1] != "=":
            raise ValueError(f"not understood: {words[i]!r}")
        name, i = words[i], i + 2
        if kinds[i] == "text":
            found[name], i = value(words[i]), i + 1
        elif words[i] == "[":
            items, i = [], i + 1
            while kinds[i] == "text":
                items.append(value(words[i]))
                i += 1
                if words[i] != ",":
                    break
                i += 1
            if words[i] != "]":
                raise ValueError(f"{name}: not an array of strings")
            found[name], i = items, i + 1
        else:
            raise ValueError(f"{name}: neither a string nor an array of strings")
    return found


def pool_toml(tree):
    path = tree / "devenv/pool.toml"
    if not path.is_file():
        return {"wrap": [], "prepare": None, "prepare_on": [], "outputs": []}
    try:
        said = parse_toml(path.read_text())
        found = {"wrap": said.get("wrap", []), "prepare": said.get("prepare"), "prepare_on": said.get("prepare_on", []),
                 "outputs": said.get("outputs", [])}
        if isinstance(found["wrap"], str):
            found["wrap"] = shlex.split(found["wrap"])
        for name in ("wrap", "prepare_on", "outputs"):
            if not isinstance(found[name], list) or not all(isinstance(x, str) for x in found[name]):
                raise ValueError(f"{name} is not an array of strings")
        if not isinstance(found["prepare"], (str, type(None))):
            raise ValueError("prepare is not a string")
    except ValueError as error:
        raise Refused(f"devenv/pool.toml: {error}", job_fault=True) from None
    if found["wrap"] and "/" in found["wrap"][0] and (tree / found["wrap"][0]).exists():
        found["wrap"][0] = str(tree / found["wrap"][0])       # the job may start in a directory below
    return found


def preparation(tree, command, patterns):
    """What a workspace has to have been prepared with: the command and the files it goes by."""
    said = hashlib.sha256(command.encode())
    for pattern in sorted(patterns):
        for path in sorted(tree.glob(pattern)):
            if path.is_file():
                said.update(f"\0{path.relative_to(tree)}\0".encode())
                said.update(hashlib.sha256(path.read_bytes()).digest())
    return said.hexdigest()


# --- the job's environment --------------------------------------------------------

_login = {"at": None, "env": {}}


def login_environment():
    """What the user's login shell exports: a service's own environment knows none of the toolchains in the home."""
    import pwd
    if _login["at"] is None or time.monotonic() - _login["at"] > 600:
        me = pwd.getpwuid(os.getuid())
        plain = {"HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name, "SHELL": os.environ.get("SHELL") or me.pw_shell or "/bin/sh",
                 "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "LANG": os.environ.get("LANG", "C.UTF-8")}
        for name in ("XDG_RUNTIME_DIR", "TMPDIR"):
            if name in os.environ:
                plain[name] = os.environ[name]
        try:
            out = subprocess.run([plain["SHELL"], "-lc", "printf '\\0start\\0'; env -0"], env=plain, cwd=me.pw_dir, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=20).stdout.decode(errors="surrogateescape")
            said = dict(line.split("=", 1) for line in out.partition("\0start\0")[2].split("\0") if "=" in line)
        except (OSError, subprocess.TimeoutExpired):
            said = {}
        for name in ("PWD", "OLDPWD", "SHLVL", "_"):
            said.pop(name, None)
        _login.update(at=time.monotonic(), env={**plain, **said})
    return dict(_login["env"])


def job_environment(grant, mark):
    asked = grant["submission"]
    needs = asked["needs"]
    cores = str(max(1, int(needs["cores"])))
    env = login_environment()
    env.update({"DEVCLOUD_JOB": str(grant["job"]), "DEVCLOUD_CORES": cores, "DEVCLOUD_GB": f"{needs['gb']:g}",
                **dict.fromkeys(("CMAKE_BUILD_PARALLEL_LEVEL", "CARGO_BUILD_JOBS", "PYTEST_XDIST_AUTO_NUM_WORKERS"), cores)})
    if grant.get("gpu") is not None:
        env.update({"DEVCLOUD_GPU": str(grant["gpu"]), "CUDA_VISIBLE_DEVICES": str(grant["gpu"]), "CUDA_DEVICE_ORDER": "PCI_BUS_ID"})
    env.update(asked.get("env") or {})
    name, _, value = mark.partition("=")
    env[name] = value
    return env
