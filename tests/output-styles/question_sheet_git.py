"""Read-only git for the question-sheet evals' simulated project, answered by git itself.

The sessions' project is a set of files in memory with a history of scripted
commits (question_sheet.Env). An agent audits its repository (`git grep`,
`git show HEAD:path`, `git log -- path`), and an invented answer that
disagrees with the files sends it off investigating, so those commands run in
a throwaway repository holding the same history and working tree. Commit ids
are the session's: git's own are mapped to and from the ones it was shown.

Only the commands of READS run, never through a shell, and never with an
option that starts a program, writes a file or reaches outside the repository
(`refused`); anything else is left to the caller.
"""
import os, re, subprocess, tempfile
from pathlib import Path

READS = {"grep", "ls-files", "show", "ls-tree", "cat-file", "hash-object", "merge-base", "blame", "check-ignore",
         "rev-list", "shortlog", "rev-parse", "log", "diff", "status", "branch", "remote", "worktree"}
UNSAFE = ("-O", "--open-files", "--output", "--ext-diff", "--textconv", "--no-index", "--exec", "--git-dir",
          "--work-tree", "-c", "-C", "--contents", "--stdin")


def refused(args, cwd):
    sub, rest = args[0], args[1:]
    if sub not in READS or (sub == "worktree" and rest[:1] != ["list"]) or \
            (sub == "remote" and rest not in ([], ["-v"])) or \
            (sub == "branch" and any(not a.startswith("-") or a[:2] in ("-d", "-D", "-m", "-M", "-c", "-C", "-f", "-u")
                                     for a in rest)) or (sub == "hash-object" and "-w" in rest):
        return True
    for a in rest:
        if sub != "grep" and a.startswith(UNSAFE) or sub == "grep" and a.startswith(("-O", "--open", "--no-index", "--ext")):
            return True
        if (a.startswith(("/", "~")) and a != cwd and not a.startswith(cwd + "/")) or ".." in a.split("/"):
            return True
    return False


class Repo:
    """The throwaway repository; `commits` oldest first, each (id, message, {relative path: text})."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory(prefix="question-sheet-")
        self.path = os.path.realpath(self.dir.name)
        self.built, self.real, self.shown, self.on_disk = None, {}, {}, {}
        self.env = {"PATH": os.environ["PATH"], "HOME": self.path + "/.git", "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "TZ": "UTC"}
        self.git("init", "-q", "-b", "csv-export")

    def git(self, *args, data=None):
        return subprocess.run(["git", *args], cwd=self.path, env=self.env, input=data, capture_output=True, timeout=120)

    def build(self, commits, main):
        key = [c[:2] for c in commits], main
        if key == self.built:
            return
        out, prev = [], {}
        put = lambda text: (b"data %d\n" % len(text.encode())) + text.encode() + b"\n"
        for i, (_, message, files) in enumerate(commits, 1):
            out.append(b"commit refs/heads/csv-export\nmark :%d\ncommitter Dana Whitfield <dana@tally.example> %d +0000\n"
                       % (i, 1795420800 - 5400 * (len(commits) - i)) + put(message))
            if i == 1:
                out.append(b"deleteall\n")
            else:
                out.append(b"from :%d\n" % (i - 1))
            out += [b"D %s\n" % p.encode() for p in prev if p not in files]
            out += [b"M 100644 inline %s\n" % p.encode() + put(t) for p, t in files.items() if prev.get(p) != t]
            prev = files
        self.git("update-ref", "-d", "refs/heads/csv-export")
        r = self.git("fast-import", "--quiet", "--force", "--export-marks=.git/session-marks", data=b"".join(out))
        if r.returncode:
            raise RuntimeError(r.stderr.decode())
        marks = dict(l.split() for l in Path(self.path, ".git/session-marks").read_text().splitlines())
        self.real = {c[0]: marks[f":{i}"] for i, c in enumerate(commits, 1)}
        self.shown = {v[:7]: k for k, v in self.real.items()}
        for ref in ("refs/heads/main", "refs/remotes/origin/main"):
            self.git("update-ref", ref, self.real[main])
        self.git("config", "remote.origin.url", "git@github.com:tally-app/tally.git")
        self.git("reset", "-q", "--mixed")
        self.built = key

    def sync(self, files):
        for p in [p for p in self.on_disk if p not in files]:
            Path(self.path, p).unlink(missing_ok=True)
        for p, text in files.items():
            if self.on_disk.get(p) != text and ".git" not in p.lower().split("/"):
                target = Path(self.path, p)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        self.on_disk = dict(files)

    def run(self, args, cwd):
        """The command's output as the session would see it."""
        mapped = [re.sub(r"\b[0-9a-f]{7,40}\b", lambda m: self.real.get(m.group(0)[:7], m.group(0)), a) for a in args]
        mapped = ["." if a == cwd else a[len(cwd) + 1:] if a.startswith(cwd + "/") else a for a in mapped]
        staged = args[0] == "diff" and ("--cached" in args or "--staged" in args)
        if staged:  # what is staged is not tracked: everything changed counts
            self.git("add", "-A")
        r = self.git(*mapped)
        if staged:
            self.git("reset", "-q", "--mixed")
        out = (r.stdout + r.stderr).decode(errors="replace").rstrip("\n").replace(self.path, cwd)
        return re.sub(r"\b[0-9a-f]{7,40}\b", lambda m: self.shown[m.group(0)[:7]] + m.group(0)[7:]
                      if m.group(0)[:7] in self.shown else m.group(0), out)
