#!/usr/bin/env python3
"""sminos_worktrees — a seat's worktree, made by sminos and removed only when
clean (the sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-
agent-tools-design.md, B6's worktree ruling, and B9).

`spawn --worktree <name>` makes the worktree here and launches the seat inside
it, never with the engine's `--worktree`: the engine's job row records the
directory it was launched in, and a wake respawns the row there, so a seat the
engine put in a worktree was woken in the main checkout (#89); and the engine
deletes a worktree it made when it removes that job. What `make` gives is what
the engine's `--worktree` gave (measured on 2.1.346):

- the path `<main checkout>/.claude/worktrees/<name>`, `name` with every
  character outside [A-Za-z0-9._-] made `-`, whichever worktree of the
  repository the spawn runs in;
- the branch `worktree-<name>`, with no upstream;
- cut from `worktree.baseRef` (base_ref): `head` the spawn directory's HEAD;
  `fresh`, the default, the mainline as this checkout knows it (origin's HEAD,
  else origin/main or origin/master; HEAD where there is no origin), never
  fetched.

An existing worktree at the path is reused as it is, and an existing branch is
checked out, never recreated or reset (the engine resets it; the ruling keeps
it). The engine's `worktree.symlinkDirectories`, `worktree.sparsePaths` and
WorktreeCreate hooks are not carried.

`retired_note` is retire's: the worktree's directory removed only when `git
status --porcelain --untracked-files=all --ignored=matching` is empty, its
branch never deleted, and a worktree that is not clean (or cannot be read, or
is locked) left in place; one line says which.
"""

import json
import os
import re
import subprocess

GIT_TIMEOUT = 120


class Refused(Exception):
    """A worktree that cannot be made as asked: nothing was launched."""


def safe_name(name):
    return re.sub(r"[^a-zA-Z0-9._-]", "-", name)


def branch_of(name):
    return "worktree-%s" % safe_name(name)


def git(cwd, *args):
    """git in `cwd`, its output captured; never raises for an exit (OSError and a timeout as a failed run)."""
    try:
        return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(["git", *args], 1, "", str(e))


def said(p):
    return (p.stderr or p.stdout or "").strip().splitlines()[-1:] or ["exit %d" % p.returncode]


def worktrees(cwd):
    """[{path, branch, locked}] of the repository `cwd` is in, the main working tree first; None outside git."""
    p = git(cwd, "worktree", "list", "--porcelain")
    if p.returncode != 0:
        return None
    out, cur = [], None
    for line in p.stdout.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            cur = {"path": value, "branch": "", "locked": None, "bare": False}
            out.append(cur)
        elif cur is not None and key == "branch":
            cur["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        elif cur is not None and key == "locked":
            cur["locked"] = value
        elif cur is not None and key == "bare":
            cur["bare"] = True
    return out


def main_root(cwd):
    """The main working tree of the repository `cwd` is in (git's first worktree); Refused outside one."""
    trees = worktrees(cwd)
    if not trees:
        raise Refused("%s is in no git repository, and a worktree is a git checkout's" % cwd)
    if trees[0]["bare"]:
        raise Refused("%s is in a bare repository, which has no main checkout to put .claude/worktrees under" % cwd)
    return trees[0]["path"]


def same(a, b):
    return os.path.realpath(a) == os.path.realpath(b)


def setting(cwd, settings_file):
    """`worktree.baseRef` as the engine would read it for a session launched in `cwd`: the user's settings (its
    config dir), the project's, the project's local ones, then the launch's own settings file, the last that names
    it winning; "" for none."""
    top = git(cwd, "rev-parse", "--show-toplevel").stdout.strip() or cwd
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    value = ""
    for path in (os.path.join(config, "settings.json"), os.path.join(top, ".claude", "settings.json"),
                 os.path.join(top, ".claude", "settings.local.json"), settings_file or ""):
        if not path:
            continue
        try:
            with open(path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        w = d.get("worktree") if isinstance(d, dict) else None
        if isinstance(w, dict) and isinstance(w.get("baseRef"), str) and w["baseRef"]:
            value = w["baseRef"]
    return value


def base_ref(cwd, settings_file=""):
    """What a new worktree branch is cut from (the module's header); Refused when the mainline is not known here."""
    if setting(cwd, settings_file) == "head":
        return "HEAD"
    if "origin" not in git(cwd, "remote").stdout.split():
        return "HEAD"
    head = git(cwd, "symbolic-ref", "-q", "refs/remotes/origin/HEAD").stdout.strip()
    for ref in ([head] if head else []) + ["refs/remotes/origin/main", "refs/remotes/origin/master"]:
        if git(cwd, "show-ref", "--verify", "--quiet", ref).returncode == 0:
            return ref
    raise Refused("this checkout knows no mainline of origin (origin/HEAD, origin/main or origin/master) to cut the "
                  "worktree's branch from: fetch origin, or set worktree.baseRef to \"head\" in Claude Code settings")


def make(cwd, name, settings_file=""):
    """The worktree `name` for a seat launched from `cwd`: its path, made or reused (the module's header)."""
    root = main_root(cwd)
    safe = safe_name(name)
    path = os.path.join(root, ".claude", "worktrees", safe)
    branch = branch_of(name)
    trees = worktrees(root) or []
    mine = next((t for t in trees if same(t["path"], path)), None)
    if mine is not None and os.path.isdir(path):
        return path
    if os.path.lexists(path):
        raise Refused("%s is there and is no worktree of %s: move it, or give another --worktree" % (path, root))
    if mine is not None:
        git(root, "worktree", "prune")   # registered, its directory gone: the registration only
    if git(root, "show-ref", "--verify", "--quiet", "refs/heads/%s" % branch).returncode == 0:
        p = git(root, "worktree", "add", path, branch)
    else:
        p = git(root, "worktree", "add", "--no-track", "-b", branch, path, base_ref(cwd, settings_file))
    if p.returncode != 0:
        raise Refused("the worktree %s was not made: git worktree add: %s" % (path, said(p)[0]))
    return path


def retired_note(seat):
    """Retire's line for a seat's worktree (the module's header), its leading two spaces included; "" for a seat
    with none."""
    name = str(seat.get("worktree") or "")
    if not name:
        return ""
    branch = branch_of(name)
    kept = "  NOTE: work is on branch %s — merge or remove its worktree yourself." % branch
    cwd = str(seat.get("cwd") or "")
    try:
        root = main_root(cwd) if cwd and os.path.isdir(cwd) else ""
    except Refused:
        root = ""
    path = os.path.join(root, ".claude", "worktrees", safe_name(name)) if root else ""
    tree = next((t for t in worktrees(root) or [] if same(t["path"], path)), None) if root else None
    if tree is None or not os.path.isdir(path):
        return kept
    if tree["locked"] is not None:
        return ("  NOTE: its worktree %s is locked (%s), so it is left in place; its branch %s is kept."
                % (path, tree["locked"] or "no reason given", branch))
    st = git(path, "status", "--porcelain", "--untracked-files=all", "--ignored=matching")
    if st.returncode != 0:
        return ("  NOTE: its worktree %s could not be read (git status: %s), so it is left in place; its branch %s "
                "is kept." % (path, said(st)[0], branch))
    if st.stdout.strip():
        return ("  NOTE: its worktree %s is not clean (changed, untracked or ignored files), so it is left in place; "
                "its work is on branch %s — merge or remove it yourself." % (path, branch))
    rm = git(root, "worktree", "remove", path)
    if rm.returncode != 0:
        return ("  NOTE: its worktree %s was clean but not removed (git worktree remove: %s); its branch %s is kept."
                % (path, said(rm)[0], branch))
    return "  NOTE: its worktree %s was clean and is removed; its branch %s is kept." % (path, branch)
