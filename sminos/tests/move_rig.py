"""Two machines of a session's move, for its tests: two folders of this one, each with its own HOME, sminos state root
and clone, and a stand-in for ssh that starts the far end as the other machine's own process.

A real move puts everything at the same absolute path (the design's D4). Here the far end maps `<root>/A/…` to
`<root>/B/…` (SMINOS_MOVE_MAP), which is all that differs.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "sminos", "scripts")
sys.path.insert(0, SCRIPTS)

SESSION = "11111111-2222-4333-8444-555555555555"
OLDER = "99999999-2222-4333-8444-555555555555"
OP = "0123456789abcdef"


def git(cwd, *args, check=True):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"))
    if check and r.returncode:
        raise AssertionError("git %s: %s" % (" ".join(args), r.stderr))
    return r.stdout.strip()


def write(path, text, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Machine:
    def __init__(self, root, name, other):
        self.name, self.root = name, os.path.join(root, name)
        self.home = os.path.join(self.root, "home")
        self.config = os.path.join(self.home, ".claude")
        self.state = os.path.join(self.config, "sminos")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.state)
        self.env = {"HOME": self.home, "SMINOS_HOME": self.state, "CLAUDE_CONFIG_DIR": self.config,
                    "CLAUDE_CODE_TMPDIR": os.path.join(self.root, "tmp"),
                    "SMINOS_MOVE_MAP": "%s=%s" % (os.path.join(root, other), self.root),
                    "GIT_CONFIG_GLOBAL": os.path.join(self.home, ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}
        write(os.path.join(self.home, ".gitconfig"), "[user]\n name = t\n email = t@t\n[init]\n defaultBranch = main\n")

    @contextlib.contextmanager
    def here(self):
        """This process as one of the machine's."""
        old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        try:
            yield
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def at(self, *parts):
        return os.path.join(self.root, *parts)


CUT = """
import os, subprocess, sys
left, p = int(sys.argv[1]), subprocess.Popen(sys.argv[2:], stdin=subprocess.PIPE)
while left:
    data = os.read(0, min(left, 65536))
    if not data:
        break
    p.stdin.write(data)
    p.stdin.flush()
    left -= len(data)
p.stdin.close()
sys.exit(p.wait())
"""


class Link:
    """What the mover gives the cargo: how to run something on the other machine. `cut_after` ends the connection once
    the far end was sent that many bytes."""

    def __init__(self, machine, cut_after=None):
        self.machine, self.cut_after = machine, cut_after

    def argv(self, _command):
        env = ["%s=%s" % kv for kv in self.machine.env.items()]
        far = ["env", *env, sys.executable, "-B", os.path.join(SCRIPTS, "sminos_cli.py"), "move-cargo"]
        if self.cut_after is None:
            return far
        return [sys.executable, "-B", "-c", CUT, str(self.cut_after), *far]


class Rig:
    def __init__(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="smv", dir="/tmp"))
        self.A, self.B = Machine(self.root, "A", "B"), Machine(self.root, "B", "A")

    def one_mac_one_linux(self):
        """Each with the temporary folder its system has: A resolves /tmp to /private/tmp, B has that name as a link."""
        for m, name, link, to in ((self.A, "private/tmp", "tmp", "private/tmp"), (self.B, "tmp", "private/tmp", "../tmp")):
            os.makedirs(m.at(name))
            os.makedirs(os.path.dirname(m.at(link)), exist_ok=True)
            os.symlink(to, m.at(link))
            m.env["SMINOS_MOVE_TMP"] = "%s=%s" % (m.at("private/tmp"), m.at("tmp"))

    def close(self):
        for base, dirs, _ in os.walk(self.root):
            for d in dirs:
                with contextlib.suppress(OSError):
                    os.chmod(os.path.join(base, d), 0o700)
        shutil.rmtree(self.root, ignore_errors=True)

    def clones(self):
        """The same project cloned on both from one origin; A knows a commit B does not."""
        with self.A.here():
            origin = os.path.join(self.root, "origin.git")
            git(self.root, "init", "-q", "--bare", origin)
            git(self.root, "clone", "-q", origin, self.A.repo)
            write(self.A.at("repo", "README"), "hello\n")
            for i in range(30):
                write(self.A.at("repo", "src", "f%d.txt" % i), "line %d\n" % i * 40)
            write(self.A.at("repo", ".gitignore"), "*.ign\nbuild/\n.claude/\n")
            git(self.A.repo, "add", "-A")
            git(self.A.repo, "commit", "-qm", "one")
            git(self.A.repo, "push", "-q", "origin", "main")
        with self.B.here():
            git(self.root, "clone", "-q", origin, self.B.repo)

    def worktree(self, name, branch=None):
        path = self.A.at("repo", ".claude", "worktrees", name)
        with self.A.here():
            git(self.A.repo, "worktree", "add", "-q", "-b", branch or "b-" + name, path, "origin/main")
        return path

    def session(self, cwd, rows=20, extra=""):
        """A session of the shape real ones have, working in `cwd` on A."""
        a, slug = self.A, "".join(c if c.isalnum() else "-" for c in cwd)
        folder = os.path.join(a.config, "projects", slug)
        line = json.dumps({"type": "user", "cwd": cwd, "sessionId": SESSION, "message": {"content": "x" * 900}}) + "\n"
        write(os.path.join(folder, SESSION + ".jsonl"), line * rows + extra)
        write(os.path.join(folder, SESSION, "subagents", "agent-a1.jsonl"), line * 3)
        write(os.path.join(folder, SESSION, "subagents", "agent-a1.meta.json"), "{}")
        write(os.path.join(folder, SESSION, "tool-results", "r1.txt"), "result")
        job = os.path.join(a.config, "jobs", SESSION[:8])
        write(os.path.join(job, "state.json"), json.dumps({"sessionId": SESSION, "cwd": cwd, "respawnFlags": []}))
        write(os.path.join(job, "tmp", "deep", "note"), "work\n")
        write(os.path.join(job, "adopt.json"), "{}")
        os.makedirs(os.path.join(a.config, "session-env", SESSION), exist_ok=True)
        self.slug, self.folder = slug, folder
        return os.path.join(folder, SESSION + ".jsonl")

    def there(self, path):
        """The path on B that stands for A's `path`, and the reverse."""
        if path.startswith(self.A.root):
            return self.B.root + path[len(self.A.root):]
        return self.A.root + path[len(self.B.root):]


def snapshot(root):
    """{rel: what is there} of a whole tree, to say that nothing in it changed."""
    out = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = os.path.join(base, name)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                out[rel] = os.readlink(p)
            elif os.path.isdir(p):
                out[rel] = None
            else:
                out[rel] = read(p)
    return out
