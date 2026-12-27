"""The worktrees a subject works in, and their equality at two ends.

    make <run>        .claude/worktrees/<run>/one and two in the rig's app: local-only commits, staged, unstaged, deleted,
                      renamed, untracked and ignored files, a link, a mode, odd names (one); a merge half done (two)
    advance           one more commit on the remote's main and in the app's checkout, the same one on every machine that has
                      had as many: how one machine's clone is newer than another's
    snapshot <run> <agent ids, by commas>   each worktree of that run and of those subagents as git and the file system
                      hold it, comparable between machines
"""
import hashlib
import json
import os
import subprocess
import sys

import common as C


def git(cwd, *args, check=True):
    env = {**C.environment(os.environ["RIG_ROOT"]), "GIT_AUTHOR_DATE": "2026-12-02T09:00:00Z",
           "GIT_COMMITTER_DATE": "2026-12-02T09:00:00Z", "GIT_OPTIONAL_LOCKS": "0"}
    p = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, errors="surrogateescape")
    if check and p.returncode:
        raise RuntimeError("git %s: %s" % (" ".join(args), p.stderr[-500:]))
    return p.stdout


def put(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, encoding="utf-8") as f:
        f.write(text)


def make(root, run):
    app = os.path.join(root, "w", "app")
    base = os.path.join(app, ".claude", "worktrees", run)
    one, two = os.path.join(base, "one"), os.path.join(base, "two")
    git(app, "worktree", "add", "-q", "-b", "rig/%s-one" % run, one, "origin/main")
    git(app, "worktree", "add", "-q", "-b", "rig/%s-two" % run, two, "origin/main")
    f = lambda d, n: os.path.join(d, "src", n)  # noqa: E731
    put(f(one, "part00.txt"), "first local commit of %s\n" % run)
    git(one, "commit", "-qam", "local only 1")
    put(f(one, "new.txt"), "second local commit\n")
    git(one, "add", "-A")
    git(one, "commit", "-qm", "local only 2")
    put(f(one, "part01.txt"), "staged\n")
    git(one, "add", "src/part01.txt")
    put(f(one, "part01.txt"), "and changed again, unstaged\n", "a")
    put(f(one, "part02.txt"), "unstaged\n", "a")
    os.unlink(f(one, "part04.txt"))
    git(one, "rm", "-q", "src/part06.txt")
    git(one, "mv", "src/part07.txt", "src/moved 07.txt")
    put(f(one, "staged-new.txt"), "new and staged, in no commit\n")
    git(one, "add", "src/staged-new.txt")
    put(os.path.join(one, "untracked", "an odd näme.txt"), "untracked\n")
    put(os.path.join(one, "ignored", "build.bin"), "ignored\n" * 1000)
    put(os.path.join(one, "scratch.tmp"), "ignored by its ending\n")
    put(os.path.join(one, "run.sh"), "#!/bin/sh\necho hi\n")
    os.chmod(os.path.join(one, "run.sh"), 0o755)
    os.symlink("src/part00.txt", os.path.join(one, "link"))
    # a merge stopped at two conflicts, one of them settled
    for name, line in (("theirs", "their line\n"), ("ours", "our line\n")):
        branch = "rig/%s-%s" % (run, name)
        git(two, "checkout", "-q", "-b", branch, "origin/main")
        for part in ("part10.txt", "part11.txt"):
            put(f(two, part), line)
        git(two, "commit", "-qam", name)
    git(two, "checkout", "-q", "rig/%s-two" % run)
    git(two, "merge", "-q", "--ff-only", "rig/%s-ours" % run)
    git(two, "merge", "-q", "rig/%s-theirs" % run, check=False)
    put(f(two, "part10.txt"), "settled\n")
    git(two, "add", "src/part10.txt")
    return {"one": one, "two": two}


def advance(root, _=None):
    app = os.path.join(root, "w", "app")
    n = len(git(app, "log", "--format=%h", "origin/main", "--", "src/later.txt").split()) + 1
    put(os.path.join(app, "src", "later.txt"), "later %d\n" % n)
    git(app, "add", "src/later.txt")
    git(app, "commit", "-qm", "later %d" % n)
    git(app, "push", "-q", "origin", "HEAD:main")
    git(app, "fetch", "-q", "origin")
    return {"main": git(app, "rev-parse", "origin/main").strip(), "later": n}


def snapshot(root, run, agents):
    app = os.path.join(root, "w", "app")
    out = {}
    for ln in git(app, "worktree", "list", "--porcelain").splitlines():
        if ln.startswith("worktree "):
            d = ln[len("worktree "):]
            if ("/%s/" % run in d or any(a in os.path.basename(d) for a in agents)) and os.path.isdir(d):
                out[os.path.relpath(d, app)] = one_tree(d)
    return out


def one_tree(d):
    gd = git(d, "rev-parse", "--absolute-git-dir").strip()
    files = {}
    for base, dirs, names in os.walk(d):
        dirs[:] = [x for x in dirs if os.path.join(base, x) != os.path.join(d, ".git")]
        for n in names + [x for x in dirs if os.path.islink(os.path.join(base, x))]:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, d)
            if rel == ".git":
                continue
            if os.path.islink(p):
                files[rel] = "-> " + os.readlink(p)
            else:
                with open(p, "rb") as f:
                    files[rel] = "%o %s" % (os.stat(p).st_mode & 0o777, hashlib.sha256(f.read()).hexdigest()[:16])
    unmerged = git(d, "ls-files", "-u")
    return {"head": git(d, "rev-parse", "HEAD").strip(), "branch": git(d, "branch", "--show-current").strip(),
            "status": git(d, "status", "--porcelain=v2", "--ignored").splitlines(),
            "index": hashlib.sha256(git(d, "ls-files", "-s").encode("utf-8", "surrogateescape")).hexdigest()[:16],
            "tree": None if unmerged else git(d, "write-tree").strip(), "unmerged": unmerged.splitlines(),
            "merge": C_read(os.path.join(gd, "MERGE_HEAD")), "locks": [n for n in os.listdir(gd) if n.endswith(".lock")],
            "local": git(d, "log", "--format=%H", "HEAD", "--not", "--remotes").split(), "files": files}


def C_read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def differences(x, y, names=("a", "b")):
    """Plain sentences for whatever two snapshots do not share."""
    out = []
    for t in sorted(set(x) | set(y)):
        if t not in x or t not in y:
            out.append("%s is only on %s" % (t, names[0] if t in x else names[1]))
            continue
        for k in sorted(set(x[t]) | set(y[t])):
            if x[t].get(k) == y[t].get(k):
                continue
            if k == "files":
                fx, fy = x[t][k], y[t][k]
                bad = sorted(n for n in set(fx) | set(fy) if fx.get(n) != fy.get(n))
                out.append("%s: %d file(s) differ: %s" % (t, len(bad), ", ".join(bad[:8])))
            else:
                out.append("%s: %s differs: %s / %s" % (t, k, str(x[t].get(k))[:160], str(y[t].get(k))[:160]))
    return out


def main(root, args):
    return make(root, args[1]) if args[0] == "make" else advance(root) if args[0] == "advance" else \
        snapshot(root, args[1], [a for a in "".join(args[2:]).split(",") if a])


if __name__ == "__main__":
    print(json.dumps(main(os.environ["RIG_ROOT"], sys.argv[1:])))
