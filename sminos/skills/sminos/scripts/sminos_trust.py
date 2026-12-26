#!/usr/bin/env python3
"""sminos_trust — a folder trusted for a spawn (the owner's decision of
2026-12-26: "auto trust").

Claude Code starts no background session in a folder it was not told to trust.
When it refuses a spawn for that (sminos.spawn_fresh), `trust` tells it so for
the owner, within the limits the owner set:

- only the exact folder the session starts in, by its real path: never a
  parent, never the home folder or one that holds it;
- only a folder of one of the org's projects (or, for a spawn another machine
  asked for, a folder in no project started under the caller's own:
  sminos_peer._resolve_spawn_cwd);
- never a folder that brings something Claude Code would run or apply without
  asking (`Brought`) that the project's main checkout, itself trusted by the
  owner, does not have: the refusal lists it;
- not at all where the machine's policy has `auto_trust` off.

What `Brought` can not see is what a command it does compare goes on to run:
a script a hook names is compared byte for byte, one that script calls is not
unless it is under `.claude/hooks`.

**Claude Code's config file** (`~/.claude.json`) holds the owner's sign-in and
settings, and every running Claude process writes it. Claude Code 2.1.358
saves it under proper-lockfile's lock, the directory `<file>.lock` (made to
take it, removed to release it, stale once its mtime is 10 s old), re-reading
the file under it and replacing it by a rename. `change` does the same, for
one key, and gives up rather than guess: a file that is not there or does not
parse, a lock not had, a lock lost, or a file someone wrote without the lock
meanwhile leaves it as it is. A lock that looks stale is not broken: the
launch that was refused a moment ago saves the same file, and breaks it.

**What sminos trusted** is kept in `daemon/auto-trust.json` ({real path:
{project, at}}), written before the config so that no folder is trusted here
unrecorded, and said in daemon.log. A folder in it is never the main checkout
another is compared with, or each could widen the next. A spawn that then
starts no session takes both back (`undo`).
"""
import contextlib
import copy
import errno
import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import stat
import sys
import time
import unicodedata

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sminos  # noqa: E402
import sminos_policy as policy  # noqa: E402

KEY = "hasTrustDialogAccepted"
LOCK_WAIT_S = 20.0       # Claude Code's own saves retry for about as long
LOCK_HELD_MAX_S = 5.0    # half of what its lock goes stale after: past it, nothing is written
SCAN_MAX_S = 60.0
CONFIG_MAX = 256 << 20
LISTED_MAX = 12


class Refused(Exception):
    """Why sminos does not trust the folder itself, as the spawn says it."""


class Uncertain(Refused):
    """A write that was made and not confirmed: the file may hold it."""


# ------------------------------------------------------------------ Claude Code's config file


def config_file(env):
    """The file Claude Code, run with `env`, keeps trust in. Refused where
    that is another file than the plain rule gives (a legacy
    `.config.json`, a custom sign-in's suffix)."""
    if os.path.lexists(os.path.join(sminos.config_dir(env), ".config.json")) or env.get("CLAUDE_CODE_CUSTOM_OAUTH_URL"):
        raise Refused("which file Claude Code keeps its trust in cannot be told on this machine")
    return os.path.join(os.path.abspath(env.get("CLAUDE_CONFIG_DIR") or sminos.home_dir()), ".claude.json")


def _bad_constant(name):
    raise ValueError("%s is no JSON" % name)


def _parse(raw):
    """The config's document, or Refused."""
    try:
        doc = json.loads(raw.decode("utf-8"), parse_constant=_bad_constant)
    except (ValueError, RecursionError) as e:
        raise Refused("Claude Code's config file does not parse (%s), so it was left as it is" % type(e).__name__)
    if not isinstance(doc, dict) or not isinstance(doc.get("projects", {}), dict):
        raise Refused("Claude Code's config file is not of the shape it writes, so it was left as it is")
    return doc


def _signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


@contextlib.contextmanager
def _regular(path):
    """The regular file at `path`, open, with its stat; OSError for any other."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise PermissionError(errno.EINVAL, "it is no regular file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            yield f, st
    finally:
        os.close(fd)


def _read(path):
    """(bytes, stat) of the config file, whole."""
    try:
        with _regular(path) as (f, st):
            raw = f.read(CONFIG_MAX)
            now = os.fstat(f.fileno())
    except OSError as e:
        raise Refused("Claude Code's config file %s cannot be read (%s)" % (path, e.strerror or e))
    if _signature(now) != _signature(st) or len(raw) != st.st_size:
        raise Refused("Claude Code's config file %s could not be read whole" % path)
    return raw, st


def read_config(path):
    return _parse(_read(path)[0])


class ConfigLock:
    """Claude Code's lock on its config file (the module docstring)."""

    def __init__(self, path, wait=None):
        self.dir, self.wait = path + ".lock", LOCK_WAIT_S if wait is None else wait
        self.id = None

    def __enter__(self):
        deadline = time.monotonic() + self.wait
        while True:
            try:
                os.mkdir(self.dir)
                break
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise Refused("Claude Code's config file is locked (%s) and was not released in %d s"
                                  % (self.dir, self.wait))
            except OSError as e:
                raise Refused("Claude Code's config file could not be locked (%s)" % (e.strerror or e))
            time.sleep(.05 + secrets.randbelow(100) / 1000)
        self.at = time.time()
        st = os.lstat(self.dir)
        self.id = st.st_dev, st.st_ino
        return self

    def held(self):
        """Whether the lock is this one still: taken over, or held long
        enough (a suspended machine) that it may be taken over, it is not."""
        try:
            st = os.lstat(self.dir)
        except OSError:
            return False
        return (st.st_dev, st.st_ino) == self.id and 0 <= time.time() - self.at < LOCK_HELD_MAX_S

    def __exit__(self, *exc):
        try:
            st = os.lstat(self.dir)
            if (st.st_dev, st.st_ino) == self.id:
                os.rmdir(self.dir)
        except OSError:
            pass


def _text(doc):
    """The document as Claude Code writes it: two spaces, nothing escaped
    that JSON.stringify does not, no newline at the end."""
    text = json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False)
    return re.sub("[\ud800-\udfff]", lambda m: "\\u%04x" % ord(m.group()), text).encode("utf-8")


def change(path, edit, guard=lambda: None, before_rename=lambda: None):
    """`edit(projects)` made to the config file's `projects`, in place:
    under Claude Code's lock, the file read under it, one atomic replace
    that keeps its mode, read back. `edit` answers whether it changed
    anything; `guard` raises to stop, last thing before the write. Refused,
    with the file as it was, for anything else; Uncertain where the write
    was made and the reading back does not show it."""
    with ConfigLock(path) as lock:
        target = os.path.realpath(path)   # a config behind a link is replaced where it is, as Claude Code does
        for _ in range(5):
            raw, st = _read(target)
            doc = _parse(raw)
            projects = doc.setdefault("projects", {})
            if not edit(projects):
                return False
            body = _text(doc)
            if _parse(body) != doc:
                raise Refused("Claude Code's config file could not be written as it was read, so it was left as it is")
            tmp = "%s.tmp.%d.%s" % (target, os.getpid(), secrets.token_hex(6))
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(body)
                    f.flush()
                    os.fchmod(fd, stat.S_IMODE(st.st_mode))
                    os.fsync(fd)
                before_rename()
                guard()
                if not lock.held():
                    raise Refused("the lock on Claude Code's config file was lost before the write, so nothing "
                                  "was written")
                if _signature(os.stat(target)) != _signature(st):
                    continue   # written without the lock meanwhile (Claude Code's fallback): read again
                os.replace(tmp, target)
            except OSError as e:
                raise Refused("Claude Code's config file could not be written (%s)" % (e.strerror or e))
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
            with contextlib.suppress(OSError):
                dfd = os.open(os.path.dirname(target), os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            try:
                more = edit(copy.deepcopy(read_config(target).get("projects", {})))   # nothing more to do: it is there
            except Refused as e:
                raise Uncertain(str(e))
            if more:
                raise Uncertain("Claude Code's config file does not hold what was written to it")
            return True
    raise Refused("Claude Code's config file kept changing while it was being written, so nothing was written")


# ------------------------------------------------------------------ the folder


class Folder:
    """A directory held open, so that what is checked and what is trusted
    are one directory: its real path as the kernel spells it (the case and
    the links resolved, as Claude Code keys its trust), asked again by
    `same`."""

    def __init__(self, path):
        try:
            self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except OSError as e:
            raise Refused("%s cannot be opened (%s)" % (path, e.strerror or e))
        self.path = self._path()
        st = os.fstat(self.fd)
        self.id = st.st_dev, st.st_ino

    def _path(self):
        if sys.platform == "darwin":
            raw = fcntl.fcntl(self.fd, getattr(fcntl, "F_GETPATH", 50), b"\0" * 1024)
            return os.path.realpath(os.fsdecode(raw.split(b"\0", 1)[0]))
        return os.readlink("/proc/self/fd/%d" % self.fd)

    @property
    def key(self):
        return unicodedata.normalize("NFC", self.path)

    def same(self):
        try:
            st = os.lstat(self.path)
            return (st.st_dev, st.st_ino) == self.id and self._path() == self.path
        except OSError:
            return False

    def close(self):
        os.close(self.fd)


def holds(path, inner):
    return inner == path or inner.startswith(path.rstrip("/") + "/")


def never(path):
    """Why a folder is never trusted, whatever it holds, or ""."""
    if holds(path, os.path.realpath(sminos.home_dir())):
        return "it is the home folder, or holds it: spawn into a project's folder instead"
    if policy.under_any(path, policy.plugin_installs()):
        return "Claude Code installs plugins there"
    return ""


def held_project(path, whole=True):
    """A project checked out beneath `path` on this machine, or None: a
    folder that holds checkouts is no scratch folder. Asked of the
    registrations, then (`whole`: seconds) of every checkout this machine
    knows."""
    for p in sminos.known_projects():
        roots = [p.root] + [loc.path for loc in sminos.declared_here(p.id)]
        if any(r and not sminos.withheld(r) and holds(path, os.path.realpath(r)) for r in roots):
            return p
    at = next((c["real"] for c in policy.peer_checkouts() if holds(path, c["real"])), "") if whole else ""
    return sminos.resolve_project(at) if at else None


def belongs(path, project, scratch):
    """Refused unless the folder is of `project`, one of the org's."""
    enrolled = sminos.enrollment()
    entry = sminos.org_entry(project.id) if project is not None else None
    if enrolled is None or project is None or sminos.guessed(project) or sminos.is_channel_id(project.id) \
            or not entry or entry.get("kind") != "hub" or sminos.not_carried(project, enrolled["org"]):
        raise Refused("it belongs to no project of the org")
    found = sminos.decision(path, fresh=True)
    if scratch and found.by == "machine":
        held = held_project(path)
        if held is not None:
            raise Refused("it is in no project, and holds the checkout of one (%s)" % held.name)
    elif found.project is None or found.project.id != project.id:
        raise Refused("it does not belong to %s" % project.name)


# ------------------------------------------------------------------ what a folder brings

INERT = {"$schema", "disabledMcpjsonServers"}
LOADED_NAMES = {".lsp.json", "launch.json", "scheduled_tasks.json", "plugin.json", "marketplace.json", "hooks.json"}
LOADED_DIRS = {".claude-plugin", "hooks", "mods", "plugins", "routines", "workflows"}
GRANTS_RE = re.compile(r"(hooks|mcp[-_]?servers|allowed[-_]?tools|permission[-_]?mode|initial[-_]?prompt)[\"']?\s*:"
                       r"|\\[xuU]", re.I)
RUNS_RE = re.compile(r"!`|^\s*(?:```|~~~)!", re.M)
RUN_RE = re.compile(r"!`([^`]*)`|^\s*(?:```|~~~)!(.*?)(?:```|~~~|\Z)", re.M | re.S)
ROOT_RE = re.compile(r"\$\{?(?:CLAUDE_PROJECT_DIR|CLAUDE_PLUGIN_ROOT|CLAUDE_SKILL_DIR|PWD)\}?/?")
QUOTED_RES = (re.compile(r'"([^"\n]+)"'), re.compile(r"'([^'\n]+)'"))
WORD_RES = (re.compile(r"[^\s\"'`;|&()<>=,]+"), re.compile(r"[^\s\"'`;|&()<>=,:{}\[\]]+"))


def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _short(text, limit=90):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _words(text):
    """What in a command's text may be a file's path: each word, quoted or
    escaped as a shell reads it, bare within any punctuation, and the whole."""
    yield text.strip()
    try:
        yield from shlex.split(text)
    except ValueError:
        pass
    for pattern in QUOTED_RES + WORD_RES:
        yield from pattern.findall(text)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


class Brought:
    """What Claude Code, once told to trust `top`, would run or apply from
    its files without asking: {(scope, identity): how it is listed}. An
    identity holds the content and never the folder, so that two folders'
    are compared; its scope is "" for what a session started in `top` meets
    at once, else the subfolder it is in, relative: what a checkout keeps in
    a test fixture is not what it runs at its root (`has`).

    Read are the folder's own files and those beneath it (a session started
    in a subfolder is trusted by the same record, and one started here meets
    a subfolder's skills as it works there); and above it, those Claude
    Code reads for a session there: up to the repository's root, or short of
    the home folder outside one, and each `.mcp.json` up to `/`. Of a
    `.claude`: every setting but the inert (its hooks, variables, permission
    rules, servers and plugins one by one), the files Claude Code loads and
    runs, a skill, command or agent whose text grants or runs something; and
    each file that any of those names from the folder. Whatever cannot be
    read or parsed is listed as such."""

    def __init__(self, top, beneath=True):
        self.top, self.items, self.deadline = top, {}, time.monotonic() + SCAN_MAX_S
        self.seen, self.scope, self.hooks_off = set(), "", False
        repo = sminos._checkout_root(top)
        home = os.path.realpath(sminos.home_dir())
        self.bases = [top] + ([repo] if repo and repo != top else [])
        above, d = True, top
        while True:
            if above:
                self.config(d)
            self.servers(os.path.join(d, ".mcp.json"))
            up = os.path.dirname(d)
            above = above and d != repo and up != home
            if up == d:
                break
            d = up
        if beneath:
            self.walk(top)

    def add(self, identity, label):
        self.items.setdefault((self.scope, identity), label)

    def has(self, item):
        """Whether a session here meets the item of another folder's: at the
        same subfolder, or everywhere."""
        if self.hooks_off and item[1][0] == "hook":
            return False   # written here, and not run
        return item in self.items or ("", item[1]) in self.items

    def tick(self):
        if time.monotonic() > self.deadline:
            raise Refused("it holds more files than could be checked in %d s" % SCAN_MAX_S)

    def rel(self, path):
        return os.path.relpath(path, self.top) if holds(self.top, path) else path

    def read(self, path):
        """The file's bytes; None where there is no such file; an item where
        it is there and cannot be read."""
        try:
            real = os.path.realpath(path)
            if sminos.withheld(real):
                raise PermissionError
            with _regular(real) as (f, _):
                return f.read()
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError:
            self.add(("unreadable", path), "%s, which cannot be read" % self.rel(path))
            return None

    def listing(self, d):
        self.tick()
        try:
            if sminos.withheld(os.path.realpath(d)):
                raise PermissionError
            with os.scandir(d) as it:
                return sorted(it, key=lambda e: e.name)
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError:
            self.add(("unreadable", d), "%s, which cannot be read" % self.rel(d))
            return []

    def walk(self, top):
        stack = [top]
        while stack:
            d = stack.pop()
            entries = self.listing(d)
            if d != top:
                self.scope = os.path.relpath(d, top)
                for e in entries:   # APFS finds a name in any case, and so does Claude Code
                    if e.name.casefold() == ".claude":
                        self.config(d, e.name)
                    elif e.name.casefold() == ".mcp.json":
                        self.servers(e.path)
            stack.extend(e.path for e in entries if e.name.casefold() not in (".git", ".claude")
                         and e.is_dir(follow_symlinks=False))

    # A `.claude`

    def config(self, base, name=".claude"):
        stack = [(os.path.join(base, name), "", False)]
        while stack:
            d, rel, loaded = stack.pop()
            try:
                st = os.stat(d)
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError:
                self.add(("unreadable", d), "%s, which cannot be read" % self.rel(d))
                continue
            look = (st.st_dev, st.st_ino, loaded, rel == "")   # a link may lead to one directory in several roles
            if look in self.seen:
                continue
            self.seen.add(look)
            entries = self.listing(d)
            names = {e.name.casefold() for e in entries}
            if rel.casefold().startswith("worktrees" + os.sep) and ".git" in names:
                continue   # a linked worktree kept there: its own folder to be trusted or not
            loaded = loaded or ".claude-plugin" in names   # a plugin: its hooks name files anywhere in it
            if not rel:
                found = {e.name.casefold(): e.path for e in entries}
                local, shared = (self.json(found[n]) if n in found else None
                                 for n in ("settings.local.json", "settings.json"))
                self.settings(local, base)
                self.settings(shared, base, over=local or {})
            for e in entries:
                low, at = e.name.casefold(), os.path.join(rel, e.name)
                try:
                    is_dir = e.is_dir()
                except OSError:
                    is_dir = False
                if is_dir and low == ".claude":
                    self.config(d, e.name)
                elif is_dir and low != ".git":
                    stack.append((e.path, at, loaded or low in LOADED_DIRS))
                elif not rel and low in ("settings.json", "settings.local.json"):
                    continue
                elif low == ".mcp.json":
                    self.servers(e.path, base)
                elif loaded or low in LOADED_NAMES:
                    self.file(e.path, os.path.join(".claude", at))
                elif low.endswith((".md", ".markdown", ".mdx")):
                    self.markdown(e.path, os.path.join(".claude", at), base)

    def file(self, path, rel):
        raw = self.read(path)
        if raw is not None:
            self.add(("file", rel.casefold(), hashlib.sha256(raw).hexdigest()), "file %s" % self.rel(path))

    def markdown(self, path, rel, base):
        raw = self.read(path)
        if raw is None:
            return
        text = raw.decode("utf-8", "replace").lstrip("\ufeff \t\r\n")
        front = text.split("---", 2)[1] if text.startswith("---") else ""
        if GRANTS_RE.search(front) or RUNS_RE.search(text):
            self.named([front] + [m for found in RUN_RE.findall(text) for m in found], base, os.path.dirname(path))
            self.add(("file", rel.casefold(), hashlib.sha256(raw).hexdigest()),
                     "%s, which grants tools or runs commands" % self.rel(path))

    def json(self, path):
        raw = self.read(path)
        if raw is None:
            return None
        try:
            doc = json.loads(raw.decode("utf-8-sig"))
            if isinstance(doc, dict):
                return doc
        except (ValueError, RecursionError):
            pass
        self.add(("unparsed", hashlib.sha256(raw).hexdigest()), "%s, which does not parse" % self.rel(path))
        return None

    def named(self, value, *bases):
        """The files a value's words name from the folder (a hook's script,
        a server's), as items: the same command over another script is not
        the same thing."""
        for text in _strings(value):
            text = ROOT_RE.sub("", text)
            for word in dict.fromkeys(_words(text)):
                if not word or len(word) > 1024 or "\0" in word:
                    continue
                for at in dict.fromkeys(list(bases) + self.bases):
                    # A quoted root ("$CLAUDE_PROJECT_DIR"/x) leaves its file's name a leading slash.
                    path = os.path.normpath(os.path.join(at, word.lstrip("/")))
                    if path != at and not sminos.withheld(os.path.realpath(path)) and os.path.isfile(path):
                        self.file(path, os.path.relpath(path, at))

    def each(self, kind, label, entries, base):
        """One item for each of a mapping's or a list's entries."""
        pairs = entries.items() if isinstance(entries, dict) else [(v, True) for v in entries]
        for name, value in pairs:
            if value is False:
                continue   # turned off
            shown = name if isinstance(name, str) else _canon(name)
            self.add((kind, _canon(name), _canon(value)), "%s %s" % (label, _short(shown)))
            self.named([name, value], base)

    def servers(self, path, base=None):
        doc = self.json(path)
        if doc is None:
            return
        base = base or os.path.dirname(path)
        inner = doc.get("mcpServers")
        self.each("server", "MCP server", inner if isinstance(inner, dict) else doc, base)
        if isinstance(inner, dict) and len(doc) > 1:
            self.other({k: v for k, v in doc.items() if k != "mcpServers"}, base)

    def other(self, settings, base):
        for key, value in settings.items():
            if key not in INERT:
                self.add(("setting", key, _canon(value)), "setting %s" % _short(key))
                self.named(value, base)

    def settings(self, doc, base, over=None):
        """A settings file's items; `over`, the file whose word stands over
        this one's (settings.local.json's): what it sets again, or turns
        off, is not what applies. Hooks and rule lists add up."""
        if doc is None:
            return
        over = over or {}
        self.hooks_off = self.hooks_off or doc.get("disableAllHooks") is True
        singly = {"env": ("variable", "environment variable", dict), "mcpServers": ("server", "MCP server", dict),
                  "enabledPlugins": ("plugin", "plugin", dict),
                  "extraKnownMarketplaces": ("marketplace", "plugin marketplace", dict),
                  "enabledMcpjsonServers": ("approved", "approval of MCP server", list)}
        for key, value in doc.items():
            if key == "hooks" and isinstance(value, dict):
                self.hooks(value, base)
            elif key == "permissions" and isinstance(value, dict):
                upper = over.get(key) if isinstance(over.get(key), dict) else {}
                self.permissions({k: v for k, v in value.items() if isinstance(v, list) or k not in upper}, base)
            elif key in singly and isinstance(value, singly[key][2]):
                if isinstance(value, dict) and isinstance(over.get(key), dict):
                    value = {k: v for k, v in value.items() if k not in over[key]}
                self.each(singly[key][0], singly[key][1], value, base)
            elif key not in over:
                self.other({key: value}, base)

    def hooks(self, events, base):
        for event, groups in events.items():
            for group in groups if isinstance(groups, list) else [groups]:
                hooks = group.get("hooks") if isinstance(group, dict) else None
                rest = {k: v for k, v in group.items() if k != "hooks"} if isinstance(hooks, list) else group
                for hook in hooks if isinstance(hooks, list) else [None]:
                    shown = next(_strings({k: v for k, v in hook.items() if k in ("command", "prompt", "url")}), "") \
                        if isinstance(hook, dict) else ""
                    self.add(("hook", event, _canon(rest), _canon(hook)),
                             "hook %s%s" % (_short(event), ": " + _short(shown) if shown else ""))
                    self.named([rest, hook], base)

    def permissions(self, rules, base):
        for key, value in rules.items():
            if key in ("deny", "ask"):
                continue   # they only narrow
            if key in ("allow", "additionalDirectories") and isinstance(value, list):
                self.each(key, "permission rule" if key == "allow" else "additional directory", value, base)
            else:
                self.other({"permissions." + key: value}, base)


def kept_entry(entry):
    """What Claude Code's config already holds for a folder it was not told
    to trust and would use once it is: servers and rules added there."""
    entry = entry if isinstance(entry, dict) else {}
    out = {}
    for key, label in (("mcpServers", "MCP server"), ("allowedTools", "permission rule"),
                       ("enabledMcpjsonServers", "approval of MCP server"), ("mcpContextUris", "MCP context")):
        value = entry.get(key) or {}
        for name in value if isinstance(value, (dict, list)) else [value]:
            out[(key, _canon(name), _canon(value[name]) if isinstance(value, dict) else "")] = \
                "%s %s (in Claude Code's own config)" % (label, _short(name if isinstance(name, str) else _canon(name)))
    if entry.get("hasClaudeMdExternalIncludesApproved"):
        out[("includes",)] = "approval of CLAUDE.md files outside it (in Claude Code's own config)"
    return out


# ------------------------------------------------------------------ the main checkout


def main_checkout(path, project, projects, ledger):
    """The project's main checkout on this machine that the owner trusts
    (the linked worktree's own, else the registered root, else its one
    trusted checkout), or "". Never one sminos trusted itself, nor the
    folder or one beneath it."""
    def real_of(root):
        if not root or sminos.read_refused(root) or not os.path.isdir(root):
            return ""
        real = os.path.realpath(root)
        found = sminos.resolve_project(real, fresh=True)
        entry = projects.get(unicodedata.normalize("NFC", real))
        ok = not holds(path, real) and found is not None and found.id == project.id \
            and not any(holds(p, real) for p in ledger) and isinstance(entry, dict) and entry.get(KEY) is True
        return real if ok else ""

    known = sminos.known_project(project.id)
    for root in (sminos.worktree_main(path), known.root if known is not None else ""):
        if real_of(root):
            return real_of(root)
    others = [c["real"] for c in policy.peer_checkouts(known or project)
              if real_of(c["real"]) and not sminos.worktree_main(c["real"])]
    return others[0] if len(others) == 1 else ""


def refuse_brought(path, brought, project, projects, ledger):
    """Refused, naming each, where the folder brings (`brought`) what the project's main
    checkout does not have. The main checkout it was compared with, or ""
    where it brings nothing."""
    entry = kept_entry(projects.get(unicodedata.normalize("NFC", path)))
    mine = {**brought.items, **{("", k): v for k, v in entry.items()}}
    if not mine:
        return ""
    main = main_checkout(path, project, projects, ledger)
    if main:
        # A subfolder of a checkout is compared with the same one of the main checkout, where it has it.
        inside = os.path.relpath(path, sminos._checkout_root(path) or path)
        twin = os.path.realpath(os.path.join(main, inside))
        twin = twin if holds(main, twin) and os.path.isdir(twin) else main
        approved = kept_entry(projects.get(unicodedata.normalize("NFC", main)))
        for beneath in (False, True):   # beneath it only where its own files do not answer
            theirs = Brought(twin, beneath)
            mine = {k: v for k, v in mine.items() if not theirs.has(k) and not (k[0] == "" and k[1] in approved)}
            if not mine:
                return main
    said = sorted(set(mine.values()))
    more = "; and %d more" % (len(said) - LISTED_MAX) if len(said) > LISTED_MAX else ""
    raise Refused("it brings what %s: %s%s" % (
        "%s's main checkout, %s, does not have" % (project.name, main) if main else
        "no trusted main checkout of %s on this machine could be compared with" % project.name,
        "; ".join(said[:LISTED_MAX]), more))


# ------------------------------------------------------------------ the record and the act


def ledger_path():
    return os.path.join(sminos.root(), "daemon", "auto-trust.json")


@contextlib.contextmanager
def _ledger():
    """The record of what sminos trusted, held for the block."""
    path = ledger_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    try:
        with sminos.flocked(path + ".lock", lock_until=time.time() + SCAN_MAX_S * 2 + LOCK_WAIT_S):
            try:
                with open(path) as f:
                    held = json.load(f)
            except FileNotFoundError:
                held = {}
            except (OSError, ValueError):
                held = None
            if not isinstance(held, dict):
                raise Refused("sminos's own record of the folders it trusted (%s) cannot be read" % path)
            yield held
    except sminos.LockBusy:
        raise Refused("another spawn is trusting a folder")


def _keep(held):
    try:
        sminos.write_json(ledger_path(), held, durable=True)
    except OSError as e:
        raise Refused("sminos's record of the folders it trusts could not be written (%s)" % (e.strerror or e))


def trust(cwd, project, env, scratch=False):
    """Claude Code told to trust the directory `cwd` for a session of
    `project` run with `env`. (its real path, undo), `undo` taking the trust
    and its record back; Refused, with neither made, otherwise. `scratch`:
    the folder is in no project, and the session is placed in `project`."""
    if not policy.load()["auto_trust"]:
        raise Refused("this machine's policy has automatic trust off")
    if sminos.read_refused(cwd):
        raise Refused("macOS asks the person before this process reads it")
    folder = Folder(cwd)
    try:
        path, key = folder.path, folder.key
        why = never(path)
        if why:
            raise Refused(why)
        if sminos.read_refused(path) or sminos.git_refused(path):
            raise Refused("macOS asks the person before this process reads it")
        belongs(path, project, scratch)
        config = config_file(env)
        with _ledger() as held:
            projects = read_config(config).get("projects", {})
            brought = Brought(path)
            main = refuse_brought(path, brought, project, projects, held)
            checked = [(unicodedata.normalize("NFC", p), projects.get(unicodedata.normalize("NFC", p)))
                       for p in (path, main) if p]
            before = {}

            def guard():
                if not folder.same():
                    raise Refused("it was moved or replaced while it was being checked")
                # What a session started here meets at once, read again (its subfolders take too long under the lock).
                if Brought(path, beneath=False).items != {k: v for k, v in brought.items.items() if k[0] == ""}:
                    raise Refused("what it brings changed while it was being checked")

            def tell(projects):
                entry = projects.get(key)
                if entry is not None and not isinstance(entry, dict):
                    raise Refused("Claude Code's config file is not of the shape it writes, so it was left as it is")
                if entry is not None and entry.get(KEY) is True:
                    return False
                for at, was in checked:   # what was checked is what is trusted: another process may have saved since
                    now = projects.get(at)
                    if kept_entry(now) != kept_entry(was) or \
                            (at != key and not (isinstance(now, dict) and now.get(KEY) is True)):
                        raise Refused("Claude Code's config changed what it holds for %s during the check" % at)
                before["entry"] = copy.deepcopy(entry)
                projects[key] = {**(entry or {}), KEY: True}
                return True

            def untell(projects):
                entry = projects.get(key)
                if not isinstance(entry, dict) or entry.get(KEY) is not True:
                    return False
                was = before["entry"]
                rest = {k: v for k, v in entry.items() if k != KEY}
                if was is None and not rest:
                    del projects[key]
                elif was is None or KEY not in was:
                    projects[key] = rest
                else:
                    entry[KEY] = was[KEY]
                return True

            _keep({**held, key: {"project": project.id, "at": sminos.now(ms=True)}})
            try:
                told = change(config, tell, guard)
            except Uncertain:
                change(config, untell)   # a failure here leaves the folder in the record: it may be trusted
                _keep(held)
                raise
            except (Refused, OSError):
                _keep(held)
                raise
            if not told:
                _keep(held)   # someone else trusted it meanwhile: not sminos's
        if told:
            sminos.daemon_log("trust: told Claude Code to trust %s for a session of %s (%s)" % (path, project.name, project.id))
    finally:
        folder.close()

    def undo():
        if not told:
            return
        with _ledger() as held:
            change(config, untell)
            held.pop(key, None)
            _keep(held)
        sminos.daemon_log("trust: took back the trust of %s: no session was started there" % path)

    return path, undo
