#!/usr/bin/env python3
"""sminos_worktrees — a seat's worktree, made by sminos, restored for a
refill and removed by retire only when it is provably the seat's and clean
(the sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-
tools-design.md, B6's worktree rules, and B9).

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

`restore` verifies a refill's checkout (its path, its branch), and gives it
back from the kept branch when a clean retire removed it; a resume never from
a new one, while a fresh fill whose checkout and branch are both gone makes
them anew, as a spawn would. `retired_note` is retire's: the directory is removed
only when the checkout is the seat's own (its path, on its branch, not
detached, no other seat's), the seat's process is confirmed stopped, and `git
status --porcelain --untracked-files=all --ignored=matching` is empty (the
links worktree.symlinkDirectories made show there, so such a worktree is
kept); the branch is never deleted; anything else is kept with a line saying
why. A seat whose working directory is inside the worktree shares it.
"""

import json
import os
import re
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


def worktrees(cwd):
    """[{path, branch, locked, bare, prunable}] of the repository `cwd` is in, the main working tree first (`branch`
    "" for a detached one); None outside git."""
    p = git(cwd, "worktree", "list", "--porcelain")
    if p.returncode != 0:
        return None
    out, cur = [], None
    for line in p.stdout.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            cur = {"path": value, "branch": "", "locked": None, "bare": False, "prunable": False}
            out.append(cur)
        elif cur is not None and key == "branch":
            cur["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        elif cur is not None and key == "locked":
            cur["locked"] = value
        elif cur is not None and key == "bare":
            cur["bare"] = True
        elif cur is not None and key == "prunable":
            cur["prunable"] = True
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


def path_of(root, name):
    return os.path.join(root, SUFFIX, safe_name(name))


def entry(root, path):
    return next((t for t in worktrees(root) or [] if same(t["path"], path)), None)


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


def make(cwd, name, settings_file=""):
    """The worktree `name` for a seat launched from `cwd`: its path, made, repaired or reused (the module's
    header); Refused, nothing made, for what is not the seat's."""
    root = main_root(cwd)
    path, branch = path_of(root, name), branch_of(name)
    e = entry(root, path)
    if e is not None and os.path.isdir(path):
        if e["branch"] != branch:
            raise Refused("%s is a worktree on %s, not %s: it is not this seat's to reuse; give another --worktree, or "
                          "move it" % (path, e["branch"] or "a detached HEAD", branch))
        return path
    if os.path.lexists(path):
        raise Refused("%s is there and is no worktree of %s: move it, or give another --worktree" % (path, root))
    base = ""
    if e is not None:
        # Registered, its directory gone: that registration alone is repaired, never the repository's others.
        if e["locked"] is not None:
            raise Refused("%s is registered and locked (%s), its directory gone: git worktree unlock it first"
                          % (path, e["locked"] or "no reason given"))
        if e["branch"] != branch:
            raise Refused("%s is registered for %s, its directory gone: not this seat's to repair"
                          % (path, e["branch"] or "a detached HEAD"))
        p = git(root, "worktree", "add", "-f", "--no-checkout", path, branch)
    elif git(root, "show-ref", "--verify", "--quiet", "refs/heads/%s" % branch).returncode == 0:
        p = git(root, "worktree", "add", "--no-checkout", path, branch)
    else:
        base = base_commit(cwd, settings_file)
        p = git(root, "worktree", "add", "--no-checkout", "--no-track", "-b", branch, path, base)
    if p.returncode != 0:
        raise Refused("the worktree %s was not made: git worktree add: %s" % (path, said(p)))
    set_up(root, path, cwd, settings_file, base)
    return path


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


def restore(seat, settings_file="", fresh=False):
    """The directory a refill launches in, its checkout verified first: the seat's cwd, its worktree (on its
    expected path) on the seat's branch, or checked out again from that kept branch when a clean retire removed
    it. Refused, with why, for a checkout on another branch or not registered there, for a resume of a gone one
    whose branch is gone too (a new branch would put an old conversation on unrelated code; a fresh fill, a new
    conversation, makes both anew from today's base as a spawn would), and for a gone cwd that is no worktree
    path or whose repository is gone. Under a WorktreeCreate hook a gone worktree is the engine's to make:
    a fresh fill launches from the main checkout (`fresh`), a resume is Refused."""
    name, cwd = str(seat.get("worktree") or ""), str(seat.get("cwd") or "")
    if not name or not cwd:
        return cwd
    tail = os.path.join(SUFFIX, safe_name(name))
    norm = os.path.normpath(cwd)
    if not norm.endswith(os.sep + tail):
        if os.path.isdir(cwd):
            return cwd   # no path of sminos's (a hook's own): nothing to hold it to
        raise Refused("the seat's directory %s is gone and is no worktree path, so it is not restored" % cwd)
    root, branch = norm[:-len(os.sep + tail)], branch_of(name)
    if not os.path.isdir(root):
        raise Refused("the seat's worktree %s is gone, and so is its repository %s" % (cwd, root))
    if not fresh and settings_file:
        # A resume launches nothing with these settings (the engine resumes under its own saved options): one that
        # cannot be read now is left out, as an unreadable layer is, never a refusal of the resume. A fresh fill
        # launches with them, and layers refuses them there.
        try:
            launch_object(settings_file)
        except (OSError, ValueError):
            settings_file = ""
    hooked = create_hook(root, settings_file)
    if os.path.isdir(cwd):
        if hooked:
            return cwd
        tree = entry(root, cwd)
        if tree is None:
            raise Refused("%s is no worktree registered in %s, so it is not the seat's checkout" % (cwd, root))
        if tree["branch"] != branch:
            raise Refused("the seat's worktree %s is on %s, not %s: switch it back, or fill another seat"
                          % (cwd, tree["branch"] or "a detached HEAD", branch))
        return cwd
    if hooked:
        if fresh:
            return root
        raise Refused("the seat's worktree %s is gone, and a WorktreeCreate hook makes its worktrees, which only the "
                      "engine runs: fill it fresh (without --resume)" % cwd)
    if not fresh and git(root, "show-ref", "--verify", "--quiet", "refs/heads/%s" % branch).returncode != 0:
        raise Refused("the seat's worktree %s is gone and so is its branch %s: there is nothing of its work to check "
                      "out again; spawn a new seat" % (cwd, branch))
    return make(root, name, settings_file)


def inside(child, parent):
    """Whether `child` is `parent` or beneath it, both canonical."""
    c, p = os.path.realpath(child), os.path.realpath(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def retired_note(seat, stopped, others=(), unread=()):
    """Retire's line for a seat's worktree (the module's header), its leading two spaces included; "" for a seat
    with none. `stopped`: True for the seat's process confirmed down, else why it is not (a string, or False).
    `others`: the other seats (their `cwd`, `worktree`, `alias`), read after that was confirmed; `unread`: the seat
    records that are there and could not be read (sminos.seats_strictly), any of which may be a seat working in
    it, so the checkout is kept while there is one."""
    name = str(seat.get("worktree") or "")
    if not name:
        return ""
    branch = branch_of(name)
    kept = "  NOTE: work is on branch %s — merge or remove its worktree yourself." % branch

    def left(why):
        return "  NOTE: its worktree %s is left in place: %s; its branch %s is kept." % (path, why, branch)
    cwd = str(seat.get("cwd") or "")
    try:
        root = main_root(cwd) if cwd and os.path.isdir(cwd) else ""
    except Refused:
        root = ""
    if not root:
        return kept
    path = path_of(root, name)
    tree = entry(root, path)
    if tree is None or not os.path.isdir(path):
        return kept
    if tree["branch"] != branch:
        return left("it is on %s, not %s, so it is not provably this seat's" % (tree["branch"] or "a detached HEAD",
                                                                                branch))
    if not same(cwd, path):
        return left("the seat runs in %s, not in it" % cwd)
    if tree["locked"] is not None:
        return left("it is locked (%s)" % (tree["locked"] or "no reason given"))
    sharing = sorted(str(o.get("alias") or "?") for o in others
                     if (o.get("cwd") and inside(str(o["cwd"]), path))
                     or (safe_name(str(o.get("worktree") or "")) == safe_name(name) and o.get("cwd")
                         and os.path.isdir(str(o["cwd"])) and same(main_root_or(str(o["cwd"])), root)))
    if sharing:
        return left("seat %s works in it too" % ", ".join(sharing))
    if unread:
        return left("%d seat record%s could not be read (%s), so whether another seat works in it is not known"
                    % (len(unread), "" if len(unread) == 1 else "s", ", ".join(map(str, unread[:3]))))
    if stopped is not True:
        return left(stopped if isinstance(stopped, str) and stopped else "the seat's process is not confirmed stopped")
    st = git(path, "status", "--porcelain", "--untracked-files=all", "--ignored=matching")
    if st.returncode != 0:
        return left("git status could not read it (%s)" % said(st))
    if st.stdout.strip():
        return ("  NOTE: its worktree %s is not clean (changed, untracked or ignored files, the links "
                "worktree.symlinkDirectories made among them), so it is left in place; its work is on branch %s — "
                "merge or remove it yourself." % (path, branch))
    rm = git(root, "worktree", "remove", path)
    if rm.returncode != 0:
        return left("it was clean, but git worktree remove refused (%s)" % said(rm))
    return "  NOTE: its worktree %s was clean and is removed; its branch %s is kept." % (path, branch)


def main_root_or(cwd):
    try:
        return main_root(cwd)
    except Refused:
        return ""
