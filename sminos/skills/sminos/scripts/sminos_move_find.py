#!/usr/bin/env python3
"""sminos_move_find — everything a session is made of on this machine
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D4, D5). Runs on Python 3.9, imports nothing of sminos.py.
Reads only.

`Finder.find()` gives the units of the cargo. A unit is one root and what is under it:

    key     its name in every pass, the same when the root moves: a session's transcript changes folder with the
            session's directory, in the middle of a pass too
    kind    what it is, which says what is left out of it (sminos_move_wire.left_out) and in what order it is placed
    shape   `file` (the root is the file), `tree`, or `files` (the paths `only` names under a root others use too)
    path    where it belongs, at both ends; `src` where it is read now, when that is behind the fence (D8)
    rule    what a file in its way at the other end means: `strict`, any change there since the last move refuses;
            `own`, a file only that end changed stays as it is there; `theirs`, what is there stays

What a session used outside its own folders is read from its calls: a worktree or folder counts by how often main and
the agents of the last days name it, which is evidence and no proof, so the check shows each with its reason and the
caller may add and leave out. What a move of this session brought here goes on with it, whatever brought it then.
"""

import json
import os
import re
import stat
import time

import sminos_move_git as gitside
from sminos_move_wire import ABSENT, Refused, at, left_out, lexists, look_at, mapped, read_json, state_root, told

RECENT = 4 * 86400        # agents whose calls still say what the session works with
NAMED_WORKTREE = 20       # so many mentions make a worktree the session's, short of better evidence
NAMED_ASK = 5             # so many are worth telling about
NAMED_FOLDER = 3
FOLDER_LIMIT = 500 << 20  # a folder outside the session's own that comes without being asked for
FOLDERS_LIMIT = 2 << 30   # all of them
FOLDER_FILES = 40000
RECORD = ("state.json", ".pending-wakeup", "parent-transcript.jsonl")   # with adopt.json*, what makes a job of a folder
TREES = "/.claude/worktrees/"
# A worktree's own name may hold a slash: three parts of a path below that folder are counted, and shared out among the
# worktrees there are.
NAME = rb"[\w.-]+(?:/[\w.-]+){0,2}"
UP = re.compile(rb"(?<![\w./-])(?:\.\./)+" + NAME)
TARGET = re.compile(rb"(?:>>?\s*|\bcd\s+|\s-C\s+|\"name\":\"(?:Write|Edit|MultiEdit|NotebookEdit)\",\"input\":\{[^{}]{0,200}?"
                    rb"\"(?:file|notebook)_path\":\")[\\\"']*([^\s\"'\\;|&<>()]+)")
CALL = re.compile(rb"\.claude/worktrees/(" + NAME + rb")|\.local/share/([\w.-]+)|(?:(?<=/private)|(?<![\w.~]))/tmp/([\w.-]+)"
                  rb"|\bssh ((?:-\S+ (?:\w+=\S+ )?)*)([a-z][\w.@-]+)")
MADE = re.compile(rb'worktree add[^;&|"]{0,240}|"name":"EnterWorktree","input":\{[^}]*\}')
PASTE = re.compile(rb"/paste-cache/([0-9a-f]{16}\.txt)")
RESULT = re.compile(rb"/projects/([\w.-]+/[0-9a-f-]{36})/(tool-results/[\w.-]+)")
NAMES_FILES = ("--settings", "--mcp-config", "--append-system-prompt-file", "--system-prompt-file", "--plugin-dir")
WORDS = ("worktrees", "share", "tmp", None, "hosts")


class Scan:
    """What a session's calls name, counted once however often it is asked: each file is read on from where the last
    reading ended."""

    def __init__(self, kept=None):
        kept = kept or {}
        self.at = kept.get("at", {})
        self.names = kept.get("names", {w: {} for w in WORDS if w})
        self.wrote = set(kept.get("wrote", []))   # what calls wrote to or changed directory to, below TREES
        self.cwds = set(kept.get("cwds", []))
        self.made = kept.get("made", "")
        self.slugs, self.pastes = set(kept.get("slugs", [])), set(kept.get("pastes", []))
        self.results = {k: set(v) for k, v in kept.get("results", {}).items()}

    def kept(self):
        return {"at": self.at, "names": self.names, "wrote": sorted(self.wrote), "cwds": sorted(self.cwds), "made": self.made,
                "slugs": sorted(self.slugs), "pastes": sorted(self.pastes), "results": {k: sorted(v) for k, v in self.results.items()}}

    def read(self, path):
        key = os.path.basename(path)
        try:
            st = os.stat(path)
        except OSError:
            return
        pos = self.at.get(key, 0)
        if pos >= st.st_size:
            return
        with open(path, "rb") as f:
            f.seek(pos)
            for line in f:
                if not line.endswith(b"\n"):
                    break   # a row still being written
                pos += len(line)
                self.row(line)
        self.at[key] = pos

    def row(self, line):
        i, cwd = line.rfind(b'"cwd":"'), None
        if i >= 0:
            cwd = line[i + 7:line.find(b'"', i + 7)].decode("utf-8", "replace")
            self.cwds.add(cwd)
        i = line.rfind(b'"slug":"')
        if i >= 0:
            self.slugs.add(line[i + 8:line.find(b'"', i + 8)].decode("utf-8", "replace"))
        if b"/paste-cache/" in line:
            self.pastes.update(m.decode() for m in PASTE.findall(line))
        if b"/tool-results/" in line:
            for m in RESULT.finditer(line):
                self.results.setdefault(m.group(1).decode(), set()).add(m.group(2).decode().rstrip("."))
        if b'"type":"tool_use"' not in line:
            return
        for m in CALL.finditer(line):
            names = self.names[WORDS[m.lastindex - 1]]
            name = m.group(m.lastindex).decode().rstrip(".")
            names[name] = names.get(name, 0) + 1
        below = lambda said: tree_name(os.path.normpath(os.path.join(cwd or "", said.decode("utf-8", "replace"))))
        for m in UP.finditer(line) if cwd and TREES in cwd + "/" else ():
            name = below(m.group(0))
            if name:
                self.names["worktrees"][name] = self.names["worktrees"].get(name, 0) + 1
        self.wrote.update(filter(None, (below(m.group(1)) for m in TARGET.finditer(line))))
        if b"worktree" in line.lower():
            for m in MADE.finditer(line):
                said = m.group(0).decode("utf-8", "replace")
                if said not in self.made:
                    self.made += said + "\n"


    def of_worktrees(self, paths):
        """{path: [times named, whether written to or entered]} of worktrees that lie below TREES."""
        rels = {p.split(TREES, 1)[1]: [0, False] for p in paths if TREES in p}
        mine = {"/".join(rel.split("/")[:3]): rel for rel in rels}

        def owner(name):
            while name and name not in mine:
                name = name.rpartition("/")[0]
            return rels.get(mine.get(name))
        for name, n in self.names["worktrees"].items():
            row = owner(name)
            if row:
                row[0] += n
        for name in self.wrote:
            row = owner(name)
            if row:
                row[1] = True
        return {p: rels[p.split(TREES, 1)[1]] for p in paths if TREES in p}


def is_file(path):
    """Whether a file is there, or would be if the way to it could be looked at: then the copy says so."""
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except PermissionError:
        return True
    except OSError:
        return False


def tree_name(path):
    """The first parts of what follows TREES in a path, or None."""
    rest = path.partition(TREES)[2].rstrip("./")
    return "/".join(rest.split("/")[:3]) or None


def brought(session):
    """{path: kind} of the worktrees and folders outside that a move of this session put down here."""
    out, root = {}, os.path.join(state_root(), "moves", "known")
    for name in os.listdir(root) if os.path.isdir(root) else []:
        if not name.endswith(".json"):   # one that is just being written, or never was to its end
            continue
        try:
            with open(os.path.join(root, name), encoding="utf-8") as f:   # what it is stands first, and its files after
                rec = json.loads(f.read(1 << 14).partition(',"entries":')[0] + "}")
        except ABSENT:
            continue
        except (OSError, ValueError) as e:
            raise Refused("%s, which says what earlier moves brought, cannot be read: %s" % (os.path.join(root, name), e))
        if session in (rec.get("sessions") or [rec.get("session")]) and rec.get("side") == "put" and rec.get("kind") in ("worktree", "outside"):
            out[rec["path"]] = rec["kind"]
    return out


def config_root(config=None):
    return os.path.realpath(config or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))


def tmp_root():
    return os.path.realpath(os.path.join(os.environ.get("CLAUDE_CODE_TMPDIR") or "/tmp", "claude-%d" % os.getuid()))


def fence_file(session, op):
    return os.path.join(state_root(), "moved", session, op, "fence.json")


def inside(path, root):
    return path == root or path.startswith(root + "/")


class Finder:
    def __init__(self, session, op=None, config=None, options=None, scan=None):
        if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", session):
            raise ValueError("%r is not a session's whole id" % (session,))
        self.session, self.op, self.config = session, op, config_root(config)
        self.options = options or {}
        self.scan = scan or Scan()
        self.behind = {}
        rec = read_json(fence_file(session, op)) if op else None
        for src, dst in (rec or {}).get("moves", []):
            self.behind.setdefault(src, dst)

    # its own files

    def slug_dirs(self):
        """The folders of `projects/`, each once: some are links to others."""
        root = os.path.join(self.config, "projects")
        with os.scandir(root) as it:
            return [e.path for e in it if not e.is_symlink() and e.is_dir()]

    def transcripts(self):
        """[(where it belongs, where it is)] of the session's conversation, the newest first. More than one only where
        an older copy was left under another folder."""
        out = []
        for d in self.slug_dirs():
            path = os.path.join(d, self.session + ".jsonl")
            now = self.behind.get(path)
            now = now if now and lexists(now) else path
            try:
                out.append((os.lstat(now).st_mtime, path, now))
            except OSError:
                pass
        return [(p, n) for _, p, n in sorted(out, reverse=True)]

    def job(self):
        """(job folder, its record, where the record is now), or (None, {}, None)."""
        d = os.path.join(self.config, "jobs", self.session[:8])
        path = os.path.join(d, "state.json")
        now = self.behind.get(path)
        now = now if now and lexists(now) else path
        said = read_json(now) or {}
        if said and self.session not in (said.get("sessionId"), said.get("resumeSessionId"), None) or not os.path.isdir(d):
            return None, {}, None
        return d, said, now

    def own(self):
        """(units, facts) of the session's own folders."""
        units, notes = [], []

        def add(key, kind, shape, path, rule="own", **more):
            units.append(dict({"key": key, "kind": kind, "shape": shape, "path": path, "rule": rule}, **more))

        found = self.transcripts()
        if not found:
            return units, {"notes": ["no transcript of %s here" % self.session], "job": {}, "folders": []}
        path, now = found[0]
        add("transcript", "transcript", "file", path, clamp=True, **({"src": now} if now != path else {}))
        for other, _ in found[1:]:
            notes.append("an older copy of the conversation stays at %s" % other)
        slug, folders = os.path.dirname(path), []
        for d in sorted(self.slug_dirs(), key=lambda d: d != slug):
            folder = os.path.join(d, self.session)
            if os.path.isdir(folder) and not os.path.islink(folder):
                folders.append(folder)
                add("folder" if d == slug else "folder:" + os.path.basename(d), "folder", "tree", folder, clamp=True)
        self.linked(add, folders)
        self.aliases(add, [u["path"] for u in units])
        job, record, _ = self.job()
        if job:
            names = [n for n in RECORD if lexists(self.behind.get(os.path.join(job, n)) or "") or lexists(os.path.join(job, n))]
            add("job", "job", "tree", job, **{"except": list(RECORD)})
            src = os.path.dirname(self.behind[os.path.join(job, "state.json")]) if self.fenced(job) else None
            add("record", "record", "files", job, only=names, **({"src": src} if src else {}))
        for name in self.starting("session-env"):
            add("env:" + name, "env", "tree", os.path.join(self.config, "session-env", name))
        for name, kind in (("file-history", "history"), ("tasks", "tasks"), ("image-cache", "images")):
            d = os.path.join(self.config, name, self.session)
            if os.path.isdir(d):
                add(name, kind, "tree", d)
        root = tmp_root()
        for slug in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            d = os.path.join(root, slug, self.session)
            if os.path.isdir(d):
                add("tmp:" + slug, "tmp", "tree", d)
        plans = [n for n in (os.listdir(os.path.join(self.config, "plans")) if self.scan.slugs and
                             os.path.isdir(os.path.join(self.config, "plans")) else [])
                 if any(n == s + ".md" or n.startswith(s + "-agent-") for s in self.scan.slugs)]
        if plans:
            add("plans", "plans", "files", os.path.join(self.config, "plans"), only=sorted(plans))
        d = os.path.join(self.config, "paste-cache")
        pastes = [n for n in sorted(self.scan.pastes) if os.path.isfile(os.path.join(d, n))]
        if pastes:
            add("pastes", "pastes", "files", d, only=pastes)
        self.launch(add, record.get("respawnFlags") or [], record.get("cwd") or "/")
        return units, {"notes": notes, "job": record, "folders": folders}

    def fenced(self, job):
        now = self.behind.get(os.path.join(job, "state.json"))
        return bool(now) and lexists(now)

    def starting(self, name):
        try:
            return sorted(n for n in os.listdir(os.path.join(self.config, name)) if n.startswith(self.session))
        except ABSENT:
            return []

    def linked(self, add, folders):
        """Files of older sessions this one goes on from: what links in `subagents/` point to, and the tool results of
        those sessions its conversation names."""
        roots, projects = {}, os.path.join(self.config, "projects")
        for folder in folders:
            for base, _, files in os.walk(os.path.join(folder, "subagents")):
                for name in files:
                    path = os.path.join(base, name)
                    if os.path.islink(path):
                        real = os.path.realpath(mapped(os.path.join(base, os.readlink(path))))
                        rel = os.path.relpath(real, projects).split("/", 2)
                        if len(rel) == 3 and rel[0] != ".." and is_file(real) and rel[1] != self.session:
                            roots.setdefault(os.path.join(projects, rel[0], rel[1]), set()).add(rel[2])
        for name, rels in self.scan.results.items():
            slug, _, old = name.partition("/")
            root = os.path.join(os.path.realpath(os.path.join(projects, slug)), old)
            rels = {r for r in rels if old and old != self.session and is_file(os.path.join(root, r))}
            if rels and inside(root, projects):
                roots.setdefault(root, set()).update(rels)
        for root, rels in sorted(roots.items()):
            add("linked:" + os.path.relpath(root, projects), "linked", "files", root, only=sorted(rels), clamp=True)

    def aliases(self, add, paths):
        """Links in `projects/` to the folders used here: a directory reached by two names has a folder under each."""
        root, slugs = os.path.join(self.config, "projects"), {p[len(self.config) + 10:].split("/")[0] for p in paths}
        names = []
        with os.scandir(root) as it:
            for e in it:
                if e.is_symlink() and os.path.basename(os.path.realpath(e.path)) in slugs:
                    names.append(e.name)
        if names:
            add("aliases", "alias", "files", root, rule="theirs", only=sorted(names))

    def launch(self, add, flags, cwd):
        """The files the session's launch options name."""
        for flag, value in named_files(flags):
            named = os.path.join(mapped(cwd), os.path.expanduser(value))
            path = os.path.realpath(named)
            there = look_at(path)
            for link in links_on(named) if there else ():   # the option names them, not what they lead to
                add("launch:" + link, "launch", "file", link)
            if flag == "--plugin-dir" and there and there[0] == "d":
                add("launch:" + path, "launch", "tree", path, rule="theirs")
            elif flag != "--plugin-dir" and there and there[0] == "f":
                add("launch:" + path, "launch", "file", path)

    # what it worked with

    def read_calls(self, folders, now):
        for _, path in self.transcripts()[:1]:
            self.scan.read(path)
        for folder in folders:
            for base, _, files in os.walk(os.path.join(folder, "subagents")):
                for name in files:
                    path = os.path.join(base, name)
                    try:
                        st = os.lstat(path)
                    except OSError:
                        continue
                    if name.endswith(".jsonl") and stat.S_ISREG(st.st_mode) and st.st_mtime > now - RECENT:
                        self.scan.read(path)

    def agents_worktrees(self, folders):
        out = {}
        for folder in folders:
            for base, _, files in os.walk(os.path.join(folder, "subagents")):
                for name in files:
                    if name.endswith(".meta.json"):
                        said = told(os.path.join(base, name))
                        if said.get("worktreePath"):
                            out[os.path.realpath(mapped(said["worktreePath"]))] = name[6:-10]
        return out

    def worktrees(self, facts, units):
        """(chosen, left, checkouts): the registered worktrees that are the session's, those it only named, and the
        main checkouts it worked in."""
        with_, without = [set(map(os.path.realpath, self.options.get(k, ()))) for k in ("with", "without")]
        record, agents = facts["job"], self.agents_worktrees(facts["folders"])
        said = {os.path.realpath(mapped(record[k])) for k in ("cwd", "worktreePath", "originCwd") if record.get(k)}
        cwds = {os.path.realpath(mapped(c)) for c in self.scan.cwds} | said
        came = {p for p, kind in brought(self.session).items() if kind == "worktree"}
        commons, checkouts = {}, {}
        for c in cwds | set(agents) | with_ | came:
            spot = gitside.locate(c) if os.path.isdir(c) else None
            if spot:
                commons.setdefault(spot["common"], spot)
                if spot["main"] and c not in came:
                    checkouts[spot["top"]] = spot
        homes = [u["path"] for u in units if u["shape"] == "tree" and u["kind"] in ("job", "tmp", "folder")]
        chosen, left = [], []
        for common in sorted(commons):
            there = gitside.worktrees(common)
            said_of = self.scan.of_worktrees([w["path"] for w in there])
            for w in there:
                path, name = w["path"], os.path.basename(w["path"])
                if w["gone"] or not os.path.isdir(path):
                    continue
                named, wrote = said_of.get(path, (0, False))
                if any(inside(c, path) for c in cwds):
                    why = "the session worked in it"
                elif path in agents:
                    why = "agent %s worked in it" % agents[path]
                elif any(inside(path, h) for h in homes):
                    why = "it lies in the session's own folder"
                elif re.search(r"[\s/\"]%s(?![\w.-])" % re.escape(name), self.scan.made):
                    why = "the session made it"
                elif named >= NAMED_WORKTREE:
                    why = "the session's calls name it %d times" % named
                elif path in with_:
                    why = "asked for"
                elif path in came:
                    why = "it came with the session"
                else:
                    if wrote:
                        left.append({"path": path, "kind": "worktree", "why": "was written to or entered by the session's calls, "
                                     "and nothing else says it is the session's"})
                    elif named >= NAMED_ASK:
                        left.append({"path": path, "kind": "worktree", "why": "named %d times, and nothing else says it is the session's" % named})
                    continue
                if path in without:
                    left.append({"path": path, "kind": "worktree", "why": "left out as asked"})
                    continue
                if any(inside(common, h) for h in homes):
                    continue   # the clone itself travels, and this with it
                chosen.append({"path": path, "session": self.session, "repo": common, "why": why, "branch": w["branch"], "head": w["head"], "locked": w["locked"]})
        return chosen, left, sorted(checkouts)

    def folders(self, units, chosen):
        """(units, left) of folders and files the session named outside everything else, in the two places sessions keep
        such things."""
        with_, without = [set(map(os.path.realpath, self.options.get(k, ()))) for k in ("with", "without")]
        came = {p for p, kind in brought(self.session).items() if kind == "outside"} - with_
        whole = with_ | came
        one, all_ = self.options.get("folder_limit", FOLDER_LIMIT), self.options.get("folders_limit", FOLDERS_LIMIT)
        share, tmp = os.path.expanduser("~/.local/share"), os.path.realpath(self.options.get("tmp") or "/tmp")
        names = [(n, os.path.join(share, name)) for name, n in self.scan.names["share"].items()]
        names += [(n, os.path.join(tmp, name)) for name, n in self.scan.names["tmp"].items()]
        out, left, total = [], [], 0
        busy = [u["path"] for u in units] + [w["path"] for w in chosen] + [w["repo"] for w in chosen] + [tmp_root(), state_root()]
        starts = {u["path"] for u in units if u["kind"] == "launch"}   # these go with a folder they lie in
        for n, path in sorted(names, key=lambda x: (-x[0], x[1])) + [(0, p) for p in sorted(whole)]:
            if path in {u["path"] for u in out + left} or os.path.basename(path).startswith(("claude-", "cc-daemon-")) or any(
                    inside(path, b) or inside(b, path) and b not in starts for b in busy):
                continue
            try:
                st = os.lstat(path)
            except OSError:
                continue
            kind = stat.S_IFMT(st.st_mode)
            if kind not in (stat.S_IFREG, stat.S_IFDIR) or n < NAMED_FOLDER and path not in whole or st.st_uid != os.getuid():
                continue
            if path in without:
                left.append({"path": path, "kind": "folder", "why": "left out as asked"})
                continue
            if os.path.isfile(os.path.join(path, ".git")):
                left.append({"path": path, "kind": "folder", "why": "a worktree the session did not work in"})
                continue
            if os.path.isdir(os.path.join(path, ".git")):
                left.append({"path": path, "kind": "checkout", "why": "a clone of its own: make one there, or fetch from this one"})
                continue
            limit = 1 << 62 if path in whole else min(one, all_ - total)
            size, files, all_of_it = measure(path, limit, 1 << 40 if path in whole else FOLDER_FILES)
            if not all_of_it:
                left.append({"path": path, "kind": "folder", "bytes": size, "more": True, "why": "larger than a folder that comes unasked"})
                continue
            total += 0 if path in whole else size
            out.append({"key": "outside:" + path + ("/" if kind == stat.S_IFDIR else ""), "kind": "outside", "shape": "tree" if kind == stat.S_IFDIR else "file",
                        "path": path, "rule": "own", "why": "it came with the session" if path in came else "the session's calls name it %d times" % n if n else "asked for"})
        return out, left

    def find(self):
        """{units, worktrees, checkouts, left, notes, hosts}: everything, as it is now."""
        now = time.time()
        units, facts = self.own()
        self.read_calls(facts["folders"], now)
        if self.scan.slugs or self.scan.results or self.scan.pastes:
            units, facts = self.own()   # what the calls add to the session's own
        chosen, left, checkouts = self.worktrees(facts, units)
        folders, more = self.folders(units, chosen)
        units += folders
        for w in chosen:
            name = gitside.admin_of(w["repo"], w["path"])
            nested = [os.path.relpath(o["path"], w["path"]) for o in gitside.worktrees(w["repo"]) if o["path"].startswith(w["path"] + "/")]
            for u in units:   # a worktree inside another unit is not that one's
                if u["shape"] == "tree" and u["kind"] != "worktree" and w["path"].startswith(u["path"] + "/"):
                    u["except"] = u.get("except", []) + [os.path.relpath(w["path"], u["path"])]
            units.append({"key": "wt:" + w["path"], "kind": "worktree", "shape": "tree", "path": w["path"], "top": w["path"],
                          "repo": w["repo"], "rule": "strict", "except": nested, "why": w["why"]})
            units.append({"key": "git:" + w["path"], "kind": "gitdir", "shape": "tree", "path": os.path.join(w["repo"], "worktrees", name),
                          "top": w["path"], "repo": w["repo"], "rule": "strict"})
            w["gitdir"] = os.path.join(w["repo"], "worktrees", name)
            for id_ in gitside.merge_memory(w["gitdir"]):
                units.append({"key": "rr:%s:%s" % (w["repo"], id_), "kind": "rerere", "shape": "tree", "rule": "theirs",
                              "path": os.path.join(w["repo"], "rr-cache", id_)})
            w["others"] = self.others(w["path"])
        units = list({u["key"]: u for u in units}.values())
        for path in sorted(set(map(os.path.realpath, self.options.get("without", ())))):
            around = [u for u in units if u["shape"] == "tree" and u["kind"] != "gitdir" and path.startswith(u["path"] + "/")]
            if around and lexists(path):
                for u in around:
                    u["except"] = u.get("except", []) + [os.path.relpath(path, u["path"])]
                more.append({"path": path, "kind": "folder", "why": "left out as asked"})
        for u in [u for u in units if u["kind"] == "launch"]:   # one owner for each path: the folder it lies in
            around = sorted((o for o in units if covers(o, u)), key=lambda o: o["rule"] == "theirs")
            if around and around[0]["rule"] == "theirs" != u["rule"]:   # a folder that yields to what is there: this does not
                for o in around:
                    o["except"] = o.get("except", []) + [os.path.relpath(u["path"], o["path"])]
            elif around:
                around[0]["starts"] = True   # the session does not start without it: not left behind for something in the way
                units.remove(u)
        return {"units": units, "worktrees": chosen, "checkouts": checkouts,
                "left": left + more, "notes": facts["notes"], "hosts": self.scan.names["hosts"]}

    def others(self, path):
        """Other live sessions whose directory is in this worktree."""
        out, d = [], os.path.join(self.config, "sessions")
        for name in os.listdir(d) if os.path.isdir(d) else []:
            said = told(os.path.join(d, name))
            if said.get("cwd") and said.get("sessionId") != self.session and inside(os.path.realpath(said["cwd"]), path):
                out.append(said.get("name") or said.get("sessionId"))
        return out


def named_files(flags):
    """[(option, value)] of the launch options that name a file or folder, in either of an option's two spellings, and
    with each of the values one may have. A value may also be the content itself."""
    out, name = [], None
    for tok in flags:
        if not isinstance(tok, str):
            name = None
        elif tok.startswith("-"):
            name, eq, value = tok.partition("=")
            if eq:
                out.append((name, value))
                name = None
        elif name:
            out.append((name, tok))
            if name != "--mcp-config":
                name = None
    return [(n, v) for n, v in out if n in NAMES_FILES and v and not v.lstrip().startswith("{")]


def links_on(path):
    """The links a path goes through, but for the system's own (/tmp)."""
    out, here, rest = [], "/", [p for p in path.split("/") if p]
    while rest and len(out) < 40:
        part = rest.pop(0)
        spot = os.path.normpath(os.path.join(here, part))
        if os.path.islink(spot):
            if os.lstat(spot).st_uid == os.getuid():
                out.append(spot)
            to = os.readlink(spot)
            here, rest = "/" if to.startswith("/") else here, [p for p in to.split("/") if p] + rest
        else:
            here = spot
    return out


def covers(unit, launch):
    """Whether the copy of a tree brings a launch file or folder already."""
    path = launch["path"]
    if unit is launch or unit["shape"] != "tree" or not inside(path, unit["path"]):
        return False
    if path == unit["path"]:
        return unit["kind"] != "launch" or unit["key"] < launch["key"]
    rel = ""
    for part in os.path.relpath(path, unit["path"]).split("/"):
        rel = rel + "/" + part if rel else part
        if left_out(unit, rel, at(unit["path"], rel), os.lstat(at(unit["path"], rel))):
            return False
    return True


def measure(path, limit=1 << 62, files=1 << 40):
    """(bytes, files, whether that is all of it): stops where it is more than wanted."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0, 0, True
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size, 1, st.st_size <= limit
    size = n = 0
    todo = [path]
    while todo:
        try:
            it = os.scandir(todo.pop())
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    todo.append(e.path)
                elif stat.S_ISREG(st.st_mode):
                    size += st.st_size
                    n += 1
        if size > limit or n > files:
            return size, n, False
    return size, n, True


__all__ = ["Finder", "Scan", "measure", "at", "json"]
