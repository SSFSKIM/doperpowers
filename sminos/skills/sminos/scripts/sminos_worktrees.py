#!/usr/bin/env python3
"""sminos_worktrees — a thread's worktree, made by sminos at spawn and
removed by retire only when it is provably the thread's alone and clean
(docs/doperpowers/specs/2026-12-18-sminos-cli-cleanup-design.md, C2.4).

`spawn --worktree <name>` makes the worktree here and launches the seat inside
it, never with the engine's `--worktree`: the engine's job row records the
directory it was launched in, and a wake respawns the row there, so a seat the
engine put in a worktree was woken in the main checkout (#89); and the engine
deletes a worktree it made when it removes that job. What `make` gives is what
the engine's `--worktree` gave (measured on 2.1.346):

- the path `<main checkout>/.claude/worktrees/<name>`, `name` with every
  character outside [A-Za-z0-9._-] made `-`, whichever worktree of the
  repository the spawn runs in;
- the branch `worktree-<name>`, with no upstream, its base commit in the
  worktree's git dir as `CLAUDE_BASE`;
- cut from `worktree.baseRef` (base_commit), resolved in the spawn's own
  directory: `head` its HEAD; `fresh`, the default, the mainline as that
  checkout knows it (origin's HEAD, else origin/main or origin/master; its HEAD
  where there is no origin), never fetched;
- `worktree.sparsePaths`: a cone-mode sparse checkout of those paths, its
  settings in the worktree's own config (the repository's
  `extensions.worktreeConfig` turned on where it was off, marked
  `claude.enabledWorktreeConfigExtension`, as the engine marks it);
- `worktree.symlinkDirectories`: each entry, a path relative to the main
  checkout that exists there and not yet in the worktree (after its sparse
  checkout: a directory left out of it is linked), whose parent the worktree
  has, linked from the worktree to the main checkout's (an absolute link);
  any other entry is passed over.

The settings are read from the user's, the project's, the project's local and
the launch's settings files, the last that names one winning. The sparse
checkout and the links are a new checkout's alone: an existing worktree at the
path is reused as it is, when it is the seat's (its expected branch); an
existing branch is checked out, never recreated or reset (the engine resets
it; the ruling keeps it). A registration of the path whose directory is gone
is repaired alone (`git worktree add -f` of that path), never by a
repository-wide prune. A WorktreeCreate hook in any of those settings files
is the engine's to run, which sminos cannot: `create_hook` tells the spawn to
keep the engine's `--worktree` for it, under the #89 wake limit.

`retired_note` is retire's: the directory is removed
only when the checkout is the seat's own (its path, on its branch, not
detached, no other seat's), the seat's process is confirmed stopped, and `git
status --porcelain --untracked-files=all --ignored=matching` is empty (the
links worktree.symlinkDirectories made show there, so such a worktree is
kept); the branch is never deleted; anything else is kept with a line saying
why. A seat whose working directory is inside the worktree shares it.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys

GIT_TIMEOUT = 120
SUFFIX = os.path.join(".claude", "worktrees")
MANAGED = ("/Library/Application Support/ClaudeCode/managed-settings.json" if sys.platform == "darwin"
           else "/etc/claude-code/managed-settings.json")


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
    return ((p.stderr or p.stdout or "").strip().splitlines() or ["exit %d" % p.returncode])[-1]


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _parse_head_branch(head_text):
    text = str(head_text or "").strip()
    if text.startswith("ref: "):
        text = text[len("ref: "):].strip()
    if text.startswith("refs/heads/"):
        return text[len("refs/heads/"):]
    return ""


def _gitdir_branch(gdir):
    """Current branch name of the checkout whose private gitdir is `gdir`,
    read via `git --git-dir <gdir> symbolic-ref -q HEAD` (works in both `files`
    and `reftable` ref formats without running global `git worktree list`, and
    compares full `refs/heads/...` so a tag with the branch name never collides)."""
    if not gdir or not os.path.isdir(gdir):
        return ""
    p = git(gdir, "--git-dir", gdir, "symbolic-ref", "-q", "HEAD")
    if p.returncode == 0:
        return _parse_head_branch(p.stdout.strip())
    return ""


def _path_refused(path, refused_fn, max_links=40):
    """Lexically check `path` and every chained symlink target along its components
    with `refused_fn` BEFORE descending into or statting any protected target.
    Fails closed (returns True) on symlink loops or unreadable links."""
    if refused_fn is None or not path:
        return False
    if refused_fn(path):
        return True
    pending = list(os.path.abspath(path).split(os.sep))
    # Preserve leading root `/`
    built = os.sep if pending and pending[0] == "" else ""
    queue = [part for part in pending if part]
    links = 0
    while queue:
        part = queue.pop(0)
        if part == ".":
            continue
        if part == "..":
            built = os.path.dirname(built) or os.sep
            if refused_fn(built):
                return True
            continue
        built = os.path.join(built, part) if built else part
        if refused_fn(built):
            return True
        if os.path.islink(built):
            links += 1
            if links > max_links:
                return True
            try:
                target = os.readlink(built)
            except OSError:
                return True
            if os.path.isabs(target):
                if refused_fn(target):
                    return True
                built = os.sep
                queue = [q for q in target.split(os.sep) if q] + queue
            else:
                parent = os.path.dirname(built) or os.sep
                cand = os.path.normpath(os.path.join(parent, target))
                if refused_fn(cand):
                    return True
                built = parent
                queue = [q for q in target.split(os.sep) if q] + queue
    return False


def common_git_dir_of(cwd):
    """Absolute common git directory for `cwd` (touches only `cwd`), or "" outside git."""
    if not cwd or not os.path.isdir(cwd):
        return ""
    p = git(cwd, "rev-parse", "--git-common-dir")
    if p.returncode != 0 or not p.stdout.strip():
        return ""
    raw = p.stdout.strip()
    return raw if os.path.isabs(raw) else os.path.abspath(os.path.join(cwd, raw))


def _is_bare_common(cgd):
    p = git(cgd, "--git-dir", cgd, "config", "--bool", "--get", "core.bare")
    return p.returncode == 0 and p.stdout.strip() == "true"


def main_root(cwd):
    """The main working tree of the repository `cwd` is in, discovered via targeted
    git queries on `cwd` alone (never calling `git worktree list`, which probes
    every unrelated linked checkout including protected folders); Refused outside git
    or in a bare repository."""
    if not cwd or not os.path.isdir(cwd):
        raise Refused("%s is in no git repository, and a worktree is a git checkout's" % cwd)
    cgd = common_git_dir_of(cwd)
    if not cgd or not os.path.isdir(cgd):
        raise Refused("%s is in no git repository, and a worktree is a git checkout's" % cwd)
    if _is_bare_common(cgd):
        raise Refused("%s is in a bare repository, which has no main checkout to put .claude/worktrees under" % cwd)
    # 1. Explicit core.worktree takes precedence (e.g. `git init --separate-git-dir <storage>/.git`).
    wt_cfg = git(cgd, "--git-dir", cgd, "config", "--get", "core.worktree")
    if wt_cfg.returncode == 0 and wt_cfg.stdout.strip():
        raw = wt_cfg.stdout.strip()
        return raw if os.path.isabs(raw) else os.path.abspath(os.path.join(cgd, raw))
    # 2. When cwd IS the main checkout (its git-dir equals the common git-dir), trust its own --show-toplevel.
    gd = git_dir_of(cwd)
    if gd and same(gd, cgd):
        top = git(cwd, "rev-parse", "--show-toplevel")
        if top.returncode == 0 and top.stdout.strip():
            return top.stdout.strip()
    # 3. Standard layout `<main_root>/.git` (only when `<main_root>` is actually a git checkout whose gitdir is `cgd`).
    if os.path.basename(cgd) == ".git":
        cand = os.path.dirname(cgd)
        if os.path.isdir(cand) and same(os.path.join(cand, ".git"), cgd):
            return cand
    raise Refused("%s is a linked worktree of a separate git directory whose main checkout cannot be determined "
                  "(core.worktree is unset)" % cwd)


def registered_worktrees(root, refused_fn=None):
    """Read linked worktree registrations directly from `<common_git_dir>/worktrees/`
    without running `git worktree list` or probing any external checkout path.
    Entries whose recorded checkout path matches `refused_fn` are skipped before
    any filesystem call touches them."""
    cgd = common_git_dir_of(root)
    if not cgd:
        return []
    wt_admin = os.path.join(cgd, "worktrees")
    if not os.path.isdir(wt_admin):
        return []
    out = []
    try:
        names = sorted(os.listdir(wt_admin))
    except OSError:
        return []
    for item in names:
        gdir = os.path.join(wt_admin, item)
        if not os.path.isdir(gdir):
            continue
        raw_gd = _read_text(os.path.join(gdir, "gitdir"))
        if not raw_gd:
            continue
        gd_path = raw_gd if os.path.isabs(raw_gd) else os.path.abspath(os.path.join(gdir, raw_gd))
        wt_path = os.path.dirname(gd_path) if os.path.basename(gd_path) == ".git" else gd_path
        if _path_refused(wt_path, refused_fn):
            continue
        lock_file = os.path.join(gdir, "locked")
        locked = _read_text(lock_file) if os.path.lexists(lock_file) else None
        out.append({"path": wt_path, "branch": _gitdir_branch(gdir), "locked": locked,
                    "gitdir": gdir, "bare": False, "prunable": False})
    return out


def worktrees(cwd):
    """[{path, branch, locked, bare, prunable}] of the repository `cwd` is in,
    reading metadata directly from `<common_git_dir>/worktrees/` (never touching
    unrelated linked worktrees); None outside git."""
    cgd = common_git_dir_of(cwd)
    if not cgd or not os.path.isdir(cgd):
        return None
    bare = _is_bare_common(cgd)
    try:
        mroot = cgd if bare else main_root(cwd)
    except Refused:
        return None
    main_entry = {"path": mroot, "branch": _gitdir_branch(cgd), "locked": None,
                  "gitdir": cgd, "bare": bare, "prunable": False}
    return [main_entry] + registered_worktrees(mroot)


def same(a, b):
    ra, rb = os.path.realpath(a), os.path.realpath(b)
    if ra == rb:
        return True
    try:
        return os.path.samefile(ra, rb)
    except OSError:
        return False


def path_of(root, name):
    return os.path.join(root, SUFFIX, safe_name(name))


def _root_identity(root):
    """Stable filesystem identity for `root` across symlinks and case-insensitive spellings."""
    real = os.path.realpath(root)
    try:
        st = os.stat(real)
        return "%d:%d" % (st.st_dev, st.st_ino)
    except OSError:
        return real.lower() if sys.platform == "darwin" else real


@contextlib.contextmanager
def worktree_lock(locks_dir, root, name):
    """Exclusive per-worktree lock held across spawn creation/reuse and retire
    ownership check + removal, preventing another alias from landing in the
    same checkout between the scan and git worktree remove."""
    key = hashlib.sha256(("%s:%s" % (_root_identity(root), safe_name(name).lower())).encode()).hexdigest()[:24]
    os.makedirs(locks_dir, mode=0o700, exist_ok=True)
    lpath = os.path.join(locks_dir, "worktree-%s.lock" % key)
    fd = os.open(lpath, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def entry(root, path, refused_fn=None):
    """Find the registered worktree entry matching `path` via direct gitdir metadata
    (skipping protected registrations before touching their paths)."""
    for t in registered_worktrees(root, refused_fn=refused_fn):
        if same(t["path"], path):
            return t
    if not _path_refused(root, refused_fn) and same(root, path):
        cgd = common_git_dir_of(root)
        return {"path": root, "branch": _gitdir_branch(cgd) if cgd else "",
                "locked": None, "gitdir": cgd, "bare": False, "prunable": False}
    return None


def launch_object(settings):
    """A launch's own settings (`--settings`: a file, `~` expanded, or a JSON object inline, as the engine takes
    either) as the object it holds; the one decoding sminos.launch_settings and layers share. OSError where the
    file cannot be read, ValueError where it holds no JSON object."""
    text = settings
    if not settings.lstrip().startswith("{"):
        with open(os.path.expanduser(settings)) as f:
            text = f.read()
    d = json.loads(text)
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    return d


def layers(cwd, settings_file):
    """The settings a session launched in `cwd` reads, lowest first: the user's file (its config dir), the
    project's, the project's local one, each read and an unreadable one left out; then the launch's own
    (`settings_file`, launch_object's: a file or inline JSON), which the launch itself would refuse unread, so it
    is Refused here too, before any worktree is made by a reading that missed it."""
    top = git(cwd, "rev-parse", "--show-toplevel").stdout.strip() or cwd
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    out = []
    for path in (os.path.join(config, "settings.json"), os.path.join(top, ".claude", "settings.json"),
                 os.path.join(top, ".claude", "settings.local.json")):
        try:
            with open(path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append(d)
    if settings_file:
        try:
            out.append(launch_object(settings_file))
        except OSError as e:
            raise Refused("--settings %s: %s" % (settings_file, e.strerror or e))
        except ValueError:
            raise Refused("--settings %s: not a JSON object" % settings_file)
    return out


def setting(cwd, settings_file, key):
    """`worktree.<key>` as the engine would read it (layers), the last that names it winning; None for none."""
    value = None
    for d in layers(cwd, settings_file):
        w = d.get("worktree")
        if isinstance(w, dict) and key in w:
            value = w[key]
    return value


def create_hook(cwd, settings_file=""):
    """Whether a WorktreeCreate hook is configured where the engine would read it (layers, and the machine's
    managed settings): the engine then makes the worktree its own way, which sminos cannot."""
    found = layers(cwd, settings_file)
    try:
        with open(MANAGED) as f:
            found.append(json.load(f))
    except (OSError, ValueError):
        pass
    return any(isinstance(d, dict) and isinstance(d.get("hooks"), dict) and d["hooks"].get("WorktreeCreate")
               for d in found)


TOKEN_FILE = "sminos-managed-token"
INIT_FILE = "sminos-initializing"


def git_dir_of(path):
    """Absolute git-dir of the checkout at `path`, or "" if git cannot read it."""
    if not path or not os.path.isdir(path):
        return ""
    p = git(path, "rev-parse", "--absolute-git-dir")
    return p.stdout.strip() if p.returncode == 0 else ""


def _pre_init_path(root, name):
    """Pre-registration setup sentinel under the main repo's common git dir,
    written before `git worktree add --no-checkout` and cleared only after
    setup and creation-token write succeed."""
    cgd = common_git_dir_of(root)
    if not cgd or not os.path.isdir(cgd):
        return ""
    key = hashlib.sha256(("%s:%s" % (_root_identity(root), safe_name(name).lower())).encode()).hexdigest()[:24]
    return os.path.join(cgd, "sminos-wt-init-%s" % key)


def read_token(path):
    """The creation token written inside a sminos-created worktree's private gitdir, else ""."""
    gd = git_dir_of(path)
    if not gd:
        return ""
    try:
        with open(os.path.join(gd, TOKEN_FILE), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def is_initializing(path, root="", name=""):
    """Whether `path` holds an incomplete-setup sentinel (either inside its
    private gitdir or the pre-registration sentinel under the common gitdir)."""
    gd = git_dir_of(path)
    if gd and os.path.lexists(os.path.join(gd, INIT_FILE)):
        return True
    if root and name:
        pre = _pre_init_path(root, name)
        if pre and os.path.lexists(pre):
            return True
    return False


def _rel_under(child, parent):
    """Relative path of `child` under `parent` using samefile ancestor matching
    (safe under case-insensitive spellings where os.path.relpath would emit `..`)."""
    cur = os.path.realpath(child)
    parts, seen = [], set()
    while cur and cur not in seen:
        seen.add(cur)
        if same(cur, parent):
            return os.path.join(*reversed(parts)) if parts else ""
        head, tail = os.path.split(cur)
        if head == cur:
            break
        parts.append(tail)
        cur = head
    return ""


def _lexical_worktree_ancestor(cwd):
    """Scan lexical path components of `cwd` for `<repo>/.claude/worktrees/<name>(/.*)?`
    so an interrupted checkout whose `.git` pointer is missing or broken still resolves
    to its parent repository and worktree name without relying on git inside `cwd`."""
    parts = os.path.normpath(os.path.abspath(cwd)).split(os.sep)
    for i in reversed(range(len(parts) - 2)):
        if parts[i] == ".claude" and parts[i + 1] == "worktrees" and parts[i + 2]:
            parent = os.sep.join(parts[:i]) or os.sep
            return parent, parts[i + 2]
    return "", ""


def managed_checkout_of(cwd, refused_fn=None):
    """If `cwd` lies inside a managed checkout under `<main_root>/.claude/worktrees/`
    (even when `.claude/worktrees` is a symlink or the checkout's `.git` pointer is
    broken from an interrupted setup), return `(main_root, name)` using targeted git
    queries and lexical protected-path checks — never running `git worktree list` or
    descending into symlink targets that `refused_fn` rejects."""
    if not cwd or _path_refused(cwd, refused_fn):
        return "", ""
    mroot = main_root_or(cwd)
    if not mroot:
        # Broken `.git` pointer or pre-git interrupted checkout: recover from lexical ancestry.
        cand_repo, cand_name = _lexical_worktree_ancestor(cwd)
        if cand_repo and cand_name and not _path_refused(cand_repo, refused_fn):
            mroot = main_root_or(cand_repo)
            if mroot and not _path_refused(mroot, refused_fn):
                wt_base = os.path.join(mroot, SUFFIX)
                if not _path_refused(wt_base, refused_fn):
                    return os.path.realpath(mroot), cand_name
        return "", ""
    if _path_refused(mroot, refused_fn):
        return "", ""
    wt_base = os.path.join(mroot, SUFFIX)
    if _path_refused(wt_base, refused_fn):
        return "", ""
    if not os.path.isdir(wt_base):
        return "", ""
    wt_base_real = os.path.realpath(wt_base)
    if _path_refused(wt_base_real, refused_fn):
        return "", ""
    top_p = git(cwd, "rev-parse", "--show-toplevel")
    top = top_p.stdout.strip() if top_p.returncode == 0 else ""
    if top and not _path_refused(top, refused_fn) and inside(top, wt_base_real) and not same(top, wt_base_real):
        rel = _rel_under(top, wt_base_real)
        if rel and rel not in (".", "..") and not rel.startswith(".." + os.sep):
            return os.path.realpath(mroot), rel
    if inside(cwd, wt_base_real) and not same(cwd, wt_base_real):
        rel = _rel_under(cwd, wt_base_real)
        first = rel.split(os.sep, 1)[0] if rel else ""
        if first and first not in (".", ".."):
            return os.path.realpath(mroot), first
    return "", ""


def base_commit(cwd, settings_file=""):
    """The commit a new worktree branch is cut from (the module's header), resolved in `cwd`; Refused when the
    mainline is not known there."""
    def commit(ref):
        p = git(cwd, "rev-parse", "--verify", "--quiet", "%s^{commit}" % ref)
        return p.stdout.strip() if p.returncode == 0 else ""
    refs = ["HEAD"]
    if setting(cwd, settings_file, "baseRef") != "head" and "origin" in git(cwd, "remote").stdout.split():
        head = git(cwd, "symbolic-ref", "-q", "refs/remotes/origin/HEAD").stdout.strip()
        refs = ([head] if head else []) + ["refs/remotes/origin/main", "refs/remotes/origin/master"]
        found = next((c for c in map(commit, refs) if c), "")
        if not found:
            raise Refused("this checkout knows no mainline of origin (origin/HEAD, origin/main or origin/master) to "
                          "cut the worktree's branch from: fetch origin, or set worktree.baseRef to \"head\" in "
                          "Claude Code settings")
        return found
    found = commit("HEAD")
    if not found:
        raise Refused("%s has no commit checked out to cut the worktree's branch from" % cwd)
    return found


def make(cwd, name, settings_file="", refused_fn=None, git_refused_fn=None):
    """The worktree `name` for a thread launched from `cwd`: `(path, managed)`,
    where `managed` is True only when sminos freshly created the checkout
    (False when reusing a pre-existing directory on its branch); Refused,
    nothing made, for what is not the thread's. Writes a pre-registration
    sentinel under the repo's common gitdir BEFORE `git worktree add --no-checkout`,
    clears it only after setup and creation-token write succeed, rolls back on
    failure, and refuses interrupted/unreadable checkouts on retry."""
    root = main_root(cwd)
    wt_base = os.path.join(root, SUFFIX)
    path, branch = path_of(root, name), branch_of(name)
    if _path_refused(wt_base, refused_fn) or _path_refused(path, refused_fn):
        raise Refused("%s is in a protected folder this process may not access" % path)
    e = entry(root, path, refused_fn=refused_fn)
    if e is not None and os.path.isdir(e["path"]):
        ep = e["path"]
        if _path_refused(ep, refused_fn) or (git_refused_fn is not None and git_refused_fn(ep)):
            raise Refused("%s is in a protected folder this process may not access" % ep)
        if is_initializing(ep, root=root, name=name):
            raise Refused("%s is an incomplete worktree left by an interrupted setup: remove it with "
                          "`git worktree remove --force %s` and retry" % (ep, ep))
        if e["branch"] != branch:
            raise Refused("%s is a worktree on %s, not %s: it is not this thread's to reuse; give another --worktree, or "
                          "move it" % (ep, e["branch"] or "a detached HEAD", branch))
        # Verify the directory on disk is genuinely this intact checkout with a valid commit and readable index.
        if not os.path.lexists(os.path.join(ep, ".git")):
            raise Refused("%s is registered as a worktree, but its .git pointer is missing: inspect it (or remove it "
                          "once verified) before retrying" % ep)
        top_p = git(ep, "rev-parse", "--show-toplevel")
        actual_gd = git_dir_of(ep)
        head_p = git(ep, "symbolic-ref", "-q", "HEAD")
        commit_p = git(ep, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        has_index = bool(actual_gd and os.path.isfile(os.path.join(actual_gd, "index")))
        index_p = git(ep, "status", "--porcelain", "--untracked-files=no") if has_index else None
        if (top_p.returncode != 0 or not same(top_p.stdout.strip(), ep)
                or not actual_gd or (e.get("gitdir") and not same(actual_gd, e["gitdir"]))
                or head_p.returncode != 0 or head_p.stdout.strip() != "refs/heads/%s" % branch
                or commit_p.returncode != 0 or not has_index or index_p.returncode != 0):
            raise Refused("%s is registered for %s, but its checkout, branch commit, or git index is unreadable: "
                          "inspect it before retrying" % (ep, branch))
        return ep, False
    if os.path.lexists(path):
        raise Refused("%s is there and is no worktree of %s: move it, or give another --worktree" % (path, root))
    pre_init = _pre_init_path(root, name)
    if not pre_init:
        raise Refused("could not locate common git directory for %s" % root)
    base = ""
    if e is not None:
        # Registered, its directory gone: that registration alone is repaired, never the repository's others.
        if e["locked"] is not None:
            raise Refused("%s is registered and locked (%s), its directory gone: git worktree unlock it first"
                          % (path, e["locked"] or "no reason given"))
        if e["branch"] != branch:
            raise Refused("%s is registered for %s, its directory gone: not this thread's to repair"
                          % (path, e["branch"] or "a detached HEAD"))
        cmd = ("worktree", "add", "-f", "--no-checkout", path, branch)
    elif git(root, "show-ref", "--verify", "--quiet", "refs/heads/%s" % branch).returncode == 0:
        cmd = ("worktree", "add", "--no-checkout", path, branch)
    else:
        base = base_commit(cwd, settings_file)
        cmd = ("worktree", "add", "--no-checkout", "--no-track", "-b", branch, path, base)
    # Record initialization BEFORE git registers the --no-checkout tree so a kill at any point
    # leaves an unmistakable incomplete marker rather than a bare checkout accepted on retry.
    with open(pre_init, "w", encoding="utf-8") as f:
        f.write("initializing\n")
        f.flush()
    registered = False
    try:
        p = git(root, *cmd)
        if p.returncode != 0:
            raise Refused("the worktree %s was not made: git worktree add: %s" % (path, said(p)))
        registered = True
        gd = git_dir_of(path)
        if not gd or not os.path.isdir(gd):
            raise Refused("the worktree %s was made, but its private git directory could not be read" % path)
        init_sentinel = os.path.join(gd, INIT_FILE)
        with open(init_sentinel, "w", encoding="utf-8") as f:
            f.write("initializing\n")
        set_up(root, path, cwd, settings_file, base)
        tok = secrets.token_hex(16)
        tok_path = os.path.join(gd, TOKEN_FILE)
        with open(tok_path, "w", encoding="utf-8") as f:
            f.write(tok + "\n")
            f.flush()
        if read_token(path) != tok:
            raise Refused("the worktree %s was made, but its creation token could not be verified" % path)
        if os.path.lexists(init_sentinel):
            os.unlink(init_sentinel)
        if os.path.lexists(pre_init):
            os.unlink(pre_init)
    except BaseException:
        if registered:
            rm = git(root, "worktree", "remove", "--force", path)
            if rm.returncode == 0:
                if base:
                    git(root, "branch", "-D", branch)
                if os.path.lexists(pre_init):
                    os.unlink(pre_init)
        elif not os.path.lexists(path) and entry(root, path, refused_fn=refused_fn) is None:
            if os.path.lexists(pre_init):
                os.unlink(pre_init)
        raise
    return path, True


def set_up(root, path, cwd, settings_file, base):
    """A new checkout's sparse checkout, its files and its links (the module's header)."""
    gitdir = git(path, "rev-parse", "--absolute-git-dir").stdout.strip()
    if base and gitdir:
        with open(os.path.join(gitdir, "CLAUDE_BASE"), "w") as f:
            f.write(base + "\n")
    sparse = setting(cwd, settings_file, "sparsePaths")
    sparse = [s for s in sparse if isinstance(s, str) and s] if isinstance(sparse, list) else []
    if sparse:
        if git(root, "config", "--bool", "extensions.worktreeConfig").stdout.strip() != "true":
            git(root, "config", "extensions.worktreeConfig", "true")
            git(root, "config", "claude.enabledWorktreeConfigExtension", "true")
        p = git(path, "sparse-checkout", "set", "--cone", *sparse)
        if p.returncode != 0:
            raise Refused("the worktree %s was made, but its sparse checkout was not set: %s" % (path, said(p)))
    p = git(path, "checkout", "-q")
    if p.returncode != 0:
        raise Refused("the worktree %s was made, but its files were not checked out: %s" % (path, said(p)))
    for rel in links_asked(cwd, settings_file):
        src, dst = os.path.join(root, rel), os.path.join(path, rel)
        if os.path.lexists(src) and not os.path.lexists(dst) and os.path.isdir(os.path.dirname(dst)):
            os.symlink(src, dst)


def links_asked(cwd, settings_file):
    """worktree.symlinkDirectories' entries a worktree may hold: relative, inside the checkout."""
    asked = setting(cwd, settings_file, "symlinkDirectories")
    out = []
    for rel in asked if isinstance(asked, list) else []:
        if isinstance(rel, str) and rel and not os.path.isabs(rel) and ".." not in rel.split("/"):
            out.append(os.path.normpath(rel))
    return out


def inside(child, parent):
    """Whether `child` is `parent` or beneath it, resolving symlinks and
    comparing filesystem identity (os.path.samefile) along ancestors so
    case-insensitive filesystems (macOS APFS) match alternate case spellings."""
    c, p = os.path.realpath(child), os.path.realpath(parent)
    if c == p or c.startswith(p.rstrip(os.sep) + os.sep):
        return True
    if not os.path.exists(p):
        return False
    cur, seen = c, set()
    while cur and cur not in seen:
        seen.add(cur)
        try:
            if os.path.samefile(cur, p):
                return True
        except OSError:
            pass
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    return False


def retired_note(seat, stopped, others=(), unread=(), threads=(), threads_unread=(),
                 locked_root="", require_token=False, refused_fn=None, git_refused_fn=None, extra_cwds=None,
                 removed_out=None, recheck_stopped=None):
    """Retire's line for a thread's worktree (C2.5), its leading two spaces
    included; "" for a thread with none. Removes the directory ONLY when:
    - `seat.get("worktree_managed") is True` (positive provenance that sminos
      freshly created this checkout; a reused pre-existing checkout or older
      record without the flag is always kept);
    - when `require_token` is True (or `seat["worktree_token"]` is set), the
      creation token inside the checkout's private gitdir matches the seat's
      token (binding ownership to the exact checkout this spawn created);
    - the checkout is registered on its expected branch, matches `seat["cwd"]`
      and the locked root, and is unlocked;
    - strict scans of BOTH seats (`others`, `unread`) and non-ended thread
      records (`threads`, `threads_unread`, including stopped human-opened
      threads, `launch.cwd`, and effective/relocated wake directories from
      `extra_cwds`) show zero unreadable or protected-folder records and zero
      other users inside `path`;
    - `stopped is True` (process confirmed down with positive readable evidence);
    - `git status --porcelain --untracked-files=all --ignored=matching` is empty.
    Never deletes the branch."""
    name = str(seat.get("worktree") or "")
    if not name:
        return ""
    branch = branch_of(name)
    kept = "  NOTE: work is on branch %s — merge or remove its worktree yourself." % branch
    cwd = str(seat.get("cwd") or "")
    if cwd and _path_refused(cwd, refused_fn):
        return ("  NOTE: its worktree %s is left in place: %s is in a protected folder this process may not read; "
                "its branch %s is kept." % (cwd, cwd, branch))
    if locked_root:
        root = locked_root
    elif require_token:
        return ("  NOTE: its worktree %s is left in place: its repository root could not be locked safely; "
                "its branch %s is kept." % (cwd or name, branch))
    else:
        try:
            root = main_root(cwd) if cwd and os.path.isdir(cwd) else ""
        except Refused:
            root = ""
    if not root:
        return kept
    path = path_of(root, name)

    def left(why):
        return "  NOTE: its worktree %s is left in place: %s; its branch %s is kept." % (path, why, branch)

    tree = entry(root, path, refused_fn=refused_fn)
    if tree is None or not os.path.isdir(tree["path"]):
        return kept
    path = tree["path"]
    if seat.get("worktree_managed") is not True:
        return left("it was not created by sminos (pre-existing or legacy checkout)")
    expected_tok = str(seat.get("worktree_token") or "")
    if require_token or expected_tok:
        actual_tok = read_token(path)
        if not expected_tok or not actual_tok or actual_tok != expected_tok:
            return left("its creation token does not match this thread (the checkout was replaced or recreated)")
    if tree["branch"] != branch:
        return left("it is on %s, not %s, so it is not provably this thread's" % (tree["branch"] or "a detached HEAD",
                                                                                  branch))
    if not same(cwd, path):
        return left("the thread runs in %s, not in it" % cwd)
    if tree["locked"] is not None:
        return left("it is locked (%s)" % (tree["locked"] or "no reason given"))

    my_id = seat.get("seat_id")
    sharing, thread_users, protected_users = [], [], []
    extra_seat_unread, extra_thread_unread = list(unread), list(threads_unread)

    def _collect_paths(kind, rec, base_paths):
        paths = [str(p) for p in base_paths if p]
        if extra_cwds is not None:
            more, bad = extra_cwds(kind, rec)
            if bad:
                (extra_seat_unread if kind == "seat" else extra_thread_unread).append(bad)
            for p in more or ():
                if p and str(p) not in paths:
                    paths.append(str(p))
        return paths

    for o in others:
        if (my_id and o.get("seat_id") == my_id) or o.get("status") == "retired" or o.get("ended"):
            continue
        label = str(o.get("alias") or "?")
        base = [o.get("cwd")]
        if isinstance(o.get("launch"), dict):
            base.append(o["launch"].get("cwd"))
        paths = _collect_paths("seat", o, base)
        matched = False
        for p in paths:
            if _path_refused(p, refused_fn):
                protected_users.append(label)
                continue
            if inside(p, path):
                matched = True
        if not matched and safe_name(str(o.get("worktree") or "")) == safe_name(name) and o.get("cwd"):
            ocwd = str(o["cwd"])
            if _path_refused(ocwd, refused_fn) or (git_refused_fn is not None and git_refused_fn(ocwd)):
                protected_users.append(label)
            elif os.path.isdir(ocwd) and same(main_root_or(ocwd), root):
                matched = True
        if matched:
            sharing.append(label)
    if sharing:
        return left("thread %s works in it too" % ", ".join(sorted(set(sharing))))

    for t in threads:
        if (my_id and t.get("thread") == my_id) or t.get("ended"):
            continue
        label = str(t.get("alias") or t.get("thread") or "?")[:12]
        base = []
        if isinstance(t.get("launch"), dict):
            base.append(t["launch"].get("cwd"))
        base.append(t.get("cwd"))
        paths = _collect_paths("thread", t, base)
        for p in paths:
            if _path_refused(p, refused_fn):
                protected_users.append(label)
                continue
            if inside(p, path):
                thread_users.append(label)
                break
    if thread_users:
        return left("stopped or active thread %s uses it too" % ", ".join(sorted(set(thread_users))))
    if protected_users:
        return left("another thread's directory (%s) is in a protected folder and cannot be verified"
                    % ", ".join(sorted(set(protected_users))))
    if extra_seat_unread:
        return left("%d seat record%s could not be read (%s), so whether another thread works in it is not known"
                    % (len(extra_seat_unread), "" if len(extra_seat_unread) == 1 else "s",
                       ", ".join(map(str, extra_seat_unread[:3]))))
    if extra_thread_unread:
        return left("%d thread record%s could not be read (%s), so whether another thread uses it is not known"
                    % (len(extra_thread_unread), "" if len(extra_thread_unread) == 1 else "s",
                       ", ".join(map(str, extra_thread_unread[:3]))))
    if stopped is not True:
        return left(stopped if isinstance(stopped, str) and stopped else "the thread's process is not confirmed stopped")
    st = git(path, "status", "--porcelain", "--untracked-files=all", "--ignored=matching")
    if st.returncode != 0:
        return left("git status could not read it (%s)" % said(st))
    if st.stdout.strip():
        return ("  NOTE: its worktree %s is not clean (changed, untracked or ignored files, the links "
                "worktree.symlinkDirectories made among them), so it is left in place; its work is on branch %s — "
                "merge or remove it yourself." % (path, branch))
    if recheck_stopped is not None:
        again = recheck_stopped()
        if again is not True:
            return left(again if isinstance(again, str) and again else "the thread's process is not confirmed stopped")
    rm = git(root, "worktree", "remove", path)
    if rm.returncode != 0:
        return left("it was clean, but git worktree remove refused (%s)" % said(rm))
    if removed_out is not None:
        removed_out.append(True)
    return "  NOTE: its worktree %s was clean and is removed; its branch %s is kept." % (path, branch)


def main_root_or(cwd):
    try:
        return main_root(cwd)
    except Refused:
        return ""
