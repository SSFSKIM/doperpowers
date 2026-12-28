#!/usr/bin/env python3
"""sminos_move_landing — the destination's end of a session's cargo
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D4, D5, X4). Runs on Python 3.9, imports nothing of sminos.py.

`serve` answers the source over the connection; `place`, `verify`, `fresh`, `take_back`, `settle` and `clean` are the
destination's own steps (sminos_move_cargo offers them to the mover).

Where things are: `$SMINOS_HOME/moves/<op>/cargo/`

    meta.json      the units, each with its number, and how far this is: receiving, sealed, placing, placed, back, settled
    index/<n>      what arrived of a unit, a line an entry, the last one holds
    stage/<n>/x    its content, beside its place and visible to nothing (on the unit's own filesystem)
    before/<n>/    what stood in its place
    expect.json    what the source said its end is: the manifest's digests and each worktree's git state
    place.json     the steps of the placing, written before the first of them
    known/<n>      each file of a unit as `verify` found it in place

and `$SMINOS_HOME/moves/kept/<op>/<try>/<path>`: work of this machine's that had to make way, or that a start taken back
again had made; `list` beside the tries names each. Outside the operation's folder, which expires: nothing removes it
but a person.

**What may be replaced.** A file that is there is replaced only where it is known: `$SMINOS_HOME/moves/known/` holds,
for each root a move put down here or left behind here, what each path was then, and whose move that was. Unchanged
since, it is that session's to update; anything else is a refusal. Two kinds of file are looser, since a command left behind may still have written them: those
of the session's own folders (LOOSE) and those git ignores in a worktree. Changed here alone, such a file stays as it is
here; changed at both ends, the one that comes takes its place and this end's is kept.

**All or nothing.** `place` judges everything again, writes its steps, then renames. A step says what was judged (inode,
size, times; a ref's commit), and is refused where that is no longer what stands there. Each can be told done or not done
from the disk, so the same list taken up after a crash completes, and read backwards takes it back.

**Trust.** An entry is recorded once its bytes were read back against the hash the source gave, and holds as long as
inode, size and times are what they were then. So neither the last pass nor `verify` reads gigabytes again. What is taken
from a file this move did not write itself (its place, a fenced copy) is read back in the stage.
"""

import contextlib
import errno
import hashlib
import io
import json
import os
import secrets
import shutil
import stat
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import sminos_move_git as gitside
from sminos_move_wire import (BLOCK, V, FarError, Heeded, Lock, Refused, LinkLost, anchors_of, at, bad_rel, blob_id, block_id,
                              cargo_dir, clone, digest, entry_of, file_id, folds, grid_id, grid_of, lexists, look_at, mapped, mark,
                              names_pid, nearest, read_frame, read_json, real, remove, rename_new, same, start_id, state_root, system, tells, told, unchanged,
                              walk, write_frame, write_json)

LOOSE = ("job", "tmp", "folder")   # of the last, its tool results alone: see `spoken`
RESERVE = 4 << 20     # held while placing, so that a full disk leaves room to take it back
OPEN = ("receiving", "sealed", "back")   # nothing of it is in place
FREE_KEEP = 2 << 30   # what a disk keeps free whatever a move needs
LOGS = 64             # folders' records held open at once: a move can hold thousands of folders, a Mac allows 256 files


# -------------------------------------------------------------------- known

def known_file(unit):
    """One record a root and way of taking it: a job's folder and the record in it are two units of one root."""
    name = ("files " if unit["shape"] == "files" else "") + unit["path"]
    return os.path.join(state_root(), "moves", "known", hashlib.sha1(os.fsencode(name)).hexdigest()[:20] + ".json")


def known_of(unit, session=None):
    """The record of `unit`'s root. With `session`, only what gives a move of that session the right to replace and
    remove what is there: what one session put down or left is its alone, and nobody's once two had a part in it. A
    worktree that was left behind anyone may bring up to date, since git's own words stand beside it."""
    rec = read_json(known_file(unit))
    if not rec or rec.get("path") != unit["path"]:
        return None
    if session is None:
        return rec
    if unit["shape"] == "files":
        return dict(rec, entries={r: e for r, e in rec["entries"].items() if owner_of(rec, r) == session})
    return rec if sessions_of(rec) == [session] or rec["side"] == "left" and unit.get("rule") == "strict" else None


def sessions_of(rec):
    return rec.get("sessions") or [rec["session"]]


def owner_of(rec, rel):
    return rec.get("owners", {}).get(rel, rec["session"])


def known_git(path, session):
    """What the last move said of the git side of the worktree at `path`."""
    return (known_of({"shape": "tree", "path": path, "rule": "strict"}, session) or {}).get("git") or {}


def keep_known(unit, entries, side, op, session, git=None):
    """What a move leaves at `unit`'s root: put down here (`put`) or left behind here (`left`)."""
    rec = {"path": unit["path"], "kind": unit["kind"], "side": side, "op": op, "session": session, "when": time.time(),
           "sessions": [session], "entries": entries}
    try:
        old = known_of(unit)
    except Refused:   # whose it was besides cannot be told: then nobody's alone
        old = {"entries": {}, "sessions": [""], "session": "", "side": side}
    if unit.get("mode"):
        rec["mode"] = unit["mode"]
    if git:
        rec["git"] = git
    if unit["shape"] == "files":   # a root whose files several sessions name one by one
        now, whose = dict(entries), {rel: session for rel in entries}
        for rel, e in (old or {}).get("entries", {}).items():
            theirs = owner_of(old, rel)
            if rel in entries and theirs == session:
                continue
            if rel in entries and side == "put":   # both brought it, alike
                whose[rel] = ""
            else:
                now[rel], whose[rel] = e, theirs
        rec.update(entries=now, owners=whose)
    elif old:
        others = [s for s in sessions_of(old) if s != session]
        if side == "left" and old["side"] == "put" and others:   # it stays theirs
            write_json(known_file(unit), dict(old, sessions=others, session=others[0]))
            return
        if side == old["side"]:
            rec["sessions"] = others + [session]
    write_json(known_file(unit), rec)


def fenced(session):
    """{path: where it is behind a fence} for the session here, the latest fence last."""
    root, out = os.path.join(state_root(), "moved", session), {}
    recs = []
    with contextlib.suppress(OSError):
        recs = [rec for rec in (told(os.path.join(root, op, "fence.json")) for op in os.listdir(root)) if rec]
    for rec in sorted(recs, key=lambda r: r.get("when", 0)):
        for src, dst in rec["moves"]:
            if lexists(dst):
                out[src] = dst
    return out


def spoken(unit, rel):
    """Whether it is a part of the conversation: written on at this end, it is another session's, and nothing to keep or
    to replace quietly."""
    return unit["kind"] in ("transcript", "record") or unit["kind"] == "folder" and not rel.startswith("tool-results/")


# ------------------------------------------------------- one end's own files

class Here:
    """What stands at a unit's place on this machine, and what is known of it."""

    def __init__(self, unit, session):
        self.unit = unit
        self.rec = known_of(unit, session)
        self.known = (self.rec or {}).get("entries") or {}
        self.there = lexists(unit["path"]) if unit["shape"] != "files" else True
        self.unread, self.other = [], set()
        root = look_at(unit["path"]) if unit["shape"] != "file" else None
        self.odd = root is not None and root[0] != "d"   # a link or a file where the folder would be: not followed
        if unit["shape"] == "files" and not self.odd:
            # A sparse unit does not walk the folders on the way to a named file. Check those
            # first, from the top down: lstat of the file itself would follow a link above it.
            parents = {p for rel in unit["only"] for p in ups(rel)}
            self.odd = any((look_at(at(unit["path"], p)) or ("d",))[0] != "d" for p in sorted(parents))
        self.found = walk(unit, unit["path"], self.unread, self.other) if self.there and not self.odd else {}
        self.ids = {}
        self.loose = set()

    def obstacles(self):
        """What look and judge both have to see, before they know what comes. A file left in
        place cannot serve as a folder, even where a command's output normally yields (loose).
        A folder holding anything of this end's own cannot make way for a file. A special file
        never travels and is never in the way unless something else needs its place."""
        drift = self.drift() if self.rec else {rel: "new" for rel in self.found}
        barriers = dict.fromkeys(self.other, "other")
        if self.unit["rule"] == "theirs":
            barriers.update((r, "leaf") for r, what in self.found.items() if what[0] != "d")
            return drift, barriers
        for rel in self.other | {r for r in self.found if r in drift or r not in self.known}:
            if rel in self.found:
                if self.found[rel][0] != "d":
                    barriers[rel] = "leaf"
                elif rel not in self.known:
                    barriers[rel] = "new folder"
            for parent in ups(rel):
                if parent in self.known and parent not in drift:
                    barriers[parent] = "folder"
        return drift, barriers

    def entry(self, rel):
        """The entry of what stands at `rel`, its content read only where the known record cannot tell."""
        if rel in self.ids:
            return self.ids[rel]
        found = self.found.get(rel)
        if found is None:
            e = None
        elif found[0] != "f":
            e = [found[0], found[1]]
        elif tells(found, self.known.get(rel)):
            e = self.known[rel]
        else:
            path = at(self.unit["path"], rel)
            ident, grid = file_id(path)
            e = entry_of(found[1], ident, grid)
        self.ids[rel] = e
        return e

    def drifted(self, rel):
        """None where `rel` is as the last move left it; else new, changed or gone."""
        found, k = self.found.get(rel), self.known.get(rel)
        if found is None:
            return "gone" if k and k[0] != "d" else None   # a folder alone is nobody's work
        if k is None:
            return "new" if found[0] != "d" else None
        if found[0] == "d" and k[0] == "d" or tells(found, k):
            return None
        if found[0] == "f" and k[0] == "f" and found[1].st_size != k[2]:
            return "changed"
        return None if same(self.entry(rel), k) else "changed"

    def drift(self):
        """{rel: what} of all that changed here since the last move, but for what a git command that changes nothing
        rewrites. `loose` has those of them that are no person's work."""
        out = {}
        for rel in set(self.found) | set(self.known):
            what = self.drifted(rel)
            if what:
                out[rel] = what
        if self.unit["kind"] == "gitdir":
            for rel in gitside.IDLE:
                out.pop(rel, None)
            git = (self.rec or {}).get("git") or {}
            if git.get("index") and self.there and lexists(os.path.join(self.unit["path"], "index")):
                top = self.unit["top"]
                if gitside.locate(top) and gitside.index_digest(top) != git["index"]:
                    out["index"] = "changed"
        elif self.unit["kind"] == "worktree":
            if out and lexists(at(self.unit["path"], ".git")):
                self.loose = gitside.ignored(self.unit["path"], sorted(out)) & set(out)
        elif self.unit["kind"] in LOOSE:
            self.loose = {rel for rel in out if not spoken(self.unit, rel)}
        return out


def blocked_by(barrier, kind):
    if barrier == "other":
        return "is there and is not a regular file, link or folder"
    if barrier == "leaf" and kind == "d":
        return "is a file here and a folder there"
    if barrier == "new folder" and kind != "d":
        return "is already a folder there"
    if barrier == "folder" and kind != "d":
        return "is a folder here with files of its own in it"
    return None


def judge(unit, incoming, here):
    """(steps, conflicts, kept, aside) of putting `incoming`, {rel: [entry, where]}, over what stands here. A step is
    ["put", rel], ["drop", rel], ["mkdir", rel], ["rmdir", rel], ["time", rel, old, new] or
    ["chmod", rel, old, new]."""
    put, drop, mkdir, rmdir, times, conflicts, kept, aside = [], [], [], [], [], [], [], []
    strict, theirs = unit["rule"] == "strict", unit["rule"] == "theirs"
    if here.odd or here.unread:
        if theirs:
            return [], [], list(incoming), []
        return [], [["", "is there, and is no folder of its own"]] if here.odd else [[rel, "cannot be looked at"] for rel in here.unread], [], []
    if strict and here.there and unit["shape"] == "tree" and here.found and here.rec is None:
        return [], [["", "is there already, and no move put or left it there"]], [], []
    drift, barriers = here.obstacles()

    def chmod(rel, base, now, new):
        """A folder's permissions: changed only where they are what the last move left."""
        if (now ^ new) & 0o777:
            if theirs or base is None or (base ^ now) & 0o777:
                kept.append(rel)
            else:
                times.append(["chmod", rel, now, new])

    if unit["shape"] == "tree" and unit.get("mode"):
        chmod("", (here.rec or {}).get("mode"), stat.S_IMODE(os.stat(unit["path"]).st_mode), unit["mode"])
    for rel, (entry, where) in incoming.items():
        why = blocked_by(barriers.get(rel), entry[0])
        if why:
            conflicts.append([rel, why])
            continue
        found = here.found.get(rel)
        if found is None:
            if where == "p":
                conflicts.append([rel, "went away while the session was being copied"])
            elif strict and rel in drift and rel not in here.loose and here.there:
                conflicts.append([rel, "was deleted here since the last move"])
            elif entry[0] == "d":
                mkdir.append(rel)
            else:
                put.append(rel)
            continue
        if entry[0] == "d" and found[0] == "d":
            chmod(rel, here.known.get(rel, [None, None])[1], found[1], entry[1])
            continue
        if theirs:   # whatever stands there stays as it is
            if not same(here.entry(rel), entry):
                kept.append(rel)
            continue
        if where == "p" and entry[0] == "f" and found[0] == "f" and tells(found, entry):
            continue
        now = here.entry(rel)
        if same(now, entry):
            if where == "s" and unit["kind"] in ("transcript", "record"):
                put.append(rel)   # a start writes on it: what stood here is only given back whole where it was set aside
            elif entry[0] == "f" and now[3] != entry[3] and not unit.get("clamp"):
                times.append(["time", rel, now[3], entry[3]])
            continue
        if rel not in drift:
            if entry[0] == "d":
                drop.append(rel)
                mkdir.append(rel)
            elif found[0] == "d":
                rmdir.append(rel)
                put.append(rel)
            else:
                put.append(rel)
            continue
        base = here.known.get(rel)
        ours_alone = base is not None and same(base, entry)   # what comes is what the last move left
        if ours_alone and not spoken(unit, rel) and (not strict or rel in here.loose):
            kept.append(rel)
        elif rel in here.loose and entry[0] != "d" and found[0] != "d":
            put.append(rel)
            aside.append(rel)
        else:
            conflicts.append([rel, "is there with other content" if base is None else "changed here since the last move"])
    if unit["shape"] == "tree":
        for rel, found in here.found.items():
            if rel in incoming or theirs:
                continue
            if rel in drift:
                if strict and rel not in here.loose:
                    conflicts.append([rel, "was made here since the last move" if drift[rel] == "new" else "changed here since the last move"])
            elif rel in here.known and rel not in barriers:
                (rmdir if found[0] == "d" else drop).append(rel)
    depth = lambda rel: rel.count("/")
    steps = ([["drop", r] for r in sorted(drop)] + [["rmdir", r] for r in sorted(rmdir, key=depth, reverse=True)]
             + [["mkdir", r] for r in sorted(mkdir, key=depth)] + [["put", r] for r in sorted(put)] + times)
    return steps, conflicts, kept, aside


# ----------------------------------------------------------------- the stage

def earlier(session):
    """[(move, its cargo folder)] of the session's tries whose copy is here and not in place: a next one goes on from it."""
    root, out = os.path.join(state_root(), "moves"), []
    for op in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        d = os.path.join(root, op, "cargo")
        meta = told(os.path.join(d, "meta.json"))
        if meta and meta.get("session") == session and meta["state"] in OPEN:
            out.append((op, d))
    return out


def copied_of(session):
    """{device: bytes} of those copies: what the next try need not find room for."""
    out = {}
    for op, _ in earlier(session):
        with contextlib.suppress(OSError, Refused):   # one that goes this moment
            l = Landing(op)
            for key, u in l.meta["units"].items():
                if lexists(u["stage"]):
                    device = str(os.lstat(u["stage"]).st_dev)
                    out[device] = out.get(device, 0) + sum(e[2] for e, where in l.load(key).values() if e[0] == "f" and where == "s")
    return out


class Landing:
    def __init__(self, op, session=None, create=False):
        self.op, self.dir = op, cargo_dir(op)
        self.meta = read_json(os.path.join(self.dir, "meta.json"))
        if self.meta is None:
            if lexists(os.path.join(self.dir, "place.json")):
                raise Refused("%s says no more how far the move %s is" % (self.dir, op))
            if not create:
                raise Refused("this machine holds no cargo of the move %s" % op)
            self.adopt(session)
        self.idx, self.logs, self.here, self.seen, self.base = {}, {}, {}, {}, {}
        self.cur = self.packing = None
        self.sound = set()   # folders of the stage that are no links
        self._fenced = None

    def adopt(self, session):
        """An earlier try of the same session's move left its cargo here: this one goes on from it."""
        for other, d in earlier(session):
            if other == self.op:
                continue
            try:
                with Lock(os.path.join(d, "lock"), wait=0):
                    meta = told(os.path.join(d, "meta.json"))   # as it is now that nobody else is at it
                    if meta.get("state") not in OPEN:
                        continue
                    write_json(os.path.join(d, "meta.json"), dict(meta, op=self.op, state="receiving"))
                    for name in ("expect.json", "place.json"):
                        remove(os.path.join(d, name))
                    # The lock file goes along; the connection holds the new folder's own.
                    for name in os.listdir(d):
                        if name != "lock":
                            os.makedirs(self.dir, mode=0o700, exist_ok=True)
                            os.rename(os.path.join(d, name), os.path.join(self.dir, name))
            except Refused:
                continue
            self.meta = read_json(os.path.join(self.dir, "meta.json"))
            for u in self.meta["units"].values():
                if u["stage"].startswith(d + "/"):
                    u["stage"] = self.dir + u["stage"][len(d):]
            self.meta["gen"] = secrets.token_hex(8)
            self.save()
            return
        self.meta = {"v": V, "op": self.op, "session": session, "state": "receiving", "units": {}, "next": 0, "gen": secrets.token_hex(8)}
        self.save()

    def record(self, name):
        """One of the move's own records that must be there by now: without it nothing is done and nothing let go."""
        said = read_json(os.path.join(self.dir, name))
        if said is None:
            raise Refused("%s is gone, and with it what this step would go by" % os.path.join(self.dir, name))
        return said

    def save(self, state=None):
        if state:
            self.meta["state"] = state
        write_json(os.path.join(self.dir, "meta.json"), self.meta)

    # units

    def units(self, wanted):
        """The units the source names, taken over under the numbers they have; what it no longer names is dropped."""
        self.need_open()
        have, new = self.meta["units"], {}
        for u in wanted:
            u = dict(u, path=mapped(u["path"]))
            for k in ("repo", "top"):
                if u.get(k):
                    u[k] = mapped(u[k])
            if any(bad_rel(r) for r in u.get("only", ())):
                raise FarError("a path that leaves its folder: %r" % (u["key"],))
            old = have.get(u["key"])
            if u["kind"] in ("worktree", "gitdir"):
                fit_worktree(u)
            if old:
                u["n"], u["stage"] = old["n"], old["stage"]
                if old["path"] != u["path"]:   # its place changed: what counted as already in place no longer does
                    self.load(u["key"])
                    for rel in [r for r, (_, w) in self.idx[u["key"]].items() if w == "p"]:
                        self.note(u["key"], rel, None)
            else:
                u["n"] = self.meta["next"]
                self.meta["next"] += 1
                u["stage"] = self.stage_root(u)
            new[u["key"]] = u
        for key in [k for k in have if k not in new]:
            remove(have[key]["stage"])
            remove(os.path.join(self.dir, "index", str(have[key]["n"])))
            self.idx.pop(key, None)
            if key in self.logs:   # named again later, the folder gets a new record
                self.logs.pop(key).close()
        self.meta["units"] = new
        self.here = {}
        self.save("receiving")
        return {"gen": self.meta["gen"]}

    def stage_root(self, unit):
        """Beside the state root, or on the unit's own filesystem where that is another one: placing is a rename."""
        near = nearest(unit["path"])
        if os.stat(near).st_dev == os.stat(self.dir).st_dev:
            return os.path.join(self.dir, "stage", str(unit["n"]))
        return os.path.join(near, ".sminos-move-%s" % self.op, str(unit["n"]))

    def staged(self, unit, rel):
        return at(unit["stage"] + "/x", rel)

    def aside(self, unit, rel):
        return at(unit["stage"] + "-before", rel or "x")

    def need_open(self):
        if self.meta["state"] not in OPEN:
            raise FarError("the cargo of this move is %s already" % self.meta["state"])

    # index

    def load(self, key):
        if key in self.idx:
            return self.idx[key]
        out = {}
        with contextlib.suppress(FileNotFoundError):
            with open(self.log_path(key), encoding="utf-8") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                    except ValueError:   # a line cut by a crash
                        continue
                    if len(row) == 1:
                        out.pop(row[0], None)
                    else:
                        out[row[0]] = row[1:]
        self.idx[key] = out
        return out

    def log_path(self, key):
        return os.path.join(self.dir, "index", str(self.meta["units"][key]["n"]))

    def note(self, key, rel, entry, where=None):
        idx = self.load(key)
        if entry is None:
            idx.pop(rel, None)
            row = [rel]
        else:
            idx[rel] = [entry, where]
            row = [rel, entry, where]
            if key in self.seen:
                self.seen[key].add(rel)
        log = self.logs.get(key)
        if log is None:
            while len(self.logs) >= LOGS:
                self.logs.pop(next(iter(self.logs))).close()
            path = self.log_path(key)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            whole = not os.path.exists(path) or not os.path.getsize(path) or tail_is_whole(path)
            log = self.logs[key] = open(path, "a", encoding="utf-8")
            if not whole:
                log.write("\n")
        log.write(json.dumps(row, separators=(",", ":")) + "\n")

    def flush(self):
        for log in self.logs.values():
            log.flush()

    def local(self, unit):
        if unit["key"] not in self.here:
            self.here[unit["key"]] = Here(unit, self.meta["session"])
        return self.here[unit["key"]]

    def seed(self, unit, rel):
        """Where else on this machine the content may lie: behind the fence of an earlier move away from here."""
        if self._fenced is None:
            self._fenced = fenced(self.meta["session"])
        path = self._fenced.get(at(unit["path"], rel))
        return path if path and os.path.isfile(path) and not os.path.islink(path) else None

    # writing

    def room(self, unit, rel):
        """The staged path, its folder made, nothing in its way. Whatever is written in the stage passes here: a name that
        is not of the unit's shape, or a link on the way, would lead out of it."""
        if bad_rel(rel) or (rel != "") != (unit["shape"] != "file") or unit["shape"] == "files" and rel not in unit["only"]:
            raise FarError("a path that leaves its folder: %r" % (rel,))
        path, up = self.staged(unit, rel), unit["stage"]
        for part in ["x"] + rel.split("/")[:-1] if rel else []:
            up += "/" + part
            if up not in self.sound:
                if lexists(up) and (os.path.islink(up) or not os.path.isdir(up)):
                    os.unlink(up)
                self.sound.add(up)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        return path

    def clear(self, unit, rel):
        path = self.room(unit, rel)
        if os.path.isdir(path) and not os.path.islink(path):
            self.sound.clear()
            idx = self.load(unit["key"])
            for r in [r for r in idx if r.startswith(rel + "/")]:
                self.note(unit["key"], r, None)
        remove(path)
        return path

    def dress(self, path, mode, mtime):
        os.chmod(path, mode)
        os.utime(path, ns=(time.time_ns(), mtime))
        return os.lstat(path)

    def settle_file(self, unit, rel, mode, mtime, ident, grid):
        path = self.staged(unit, rel)
        self.note(unit["key"], rel, entry_of(self.dress(path, mode, mtime), ident, grid), "s")

    def holds(self, unit, rel):
        """The valid entry of what is staged at `rel`, or None."""
        got = self.load(unit["key"]).get(rel)
        if not got or got[1] != "s" or got[0][0] != "f":
            return None
        try:
            st = os.lstat(self.staged(unit, rel))
        except OSError:
            return None
        return got[0] if stat.S_ISREG(st.st_mode) and tells(("f", st), got[0]) else None

    def in_place(self, unit, rel, mode, size, mtime, ident):
        """The file that stands at its place already, where it is that very file."""
        if unit["kind"] in ("transcript", "record"):
            return False
        here = self.local(unit)
        found = here.found.get(rel)
        if not found or found[0] != "f" or found[1].st_size != size or stat.S_IMODE(found[1].st_mode) != mode:
            return False
        e = here.entry(rel)
        if e[4] != ident:
            return False
        if self.load(unit["key"]).get(rel, [None, "p"])[1] == "s":
            remove(self.staged(unit, rel))
        self.note_in_place(unit, rel, e, mtime)
        return True

    def note_in_place(self, unit, rel, e, mtime):
        """`e` stands at its place; where its time is to change, no stat can vouch for it until then."""
        timed = e[3] == mtime or unit.get("clamp")
        self.note(unit["key"], rel, e if timed else e[:3] + [mtime, e[4], e[5], 0, 0], "p")

    # requests

    def offer(self, head):
        unit = self.meta["units"][head["key"]]
        want, ask = [], []
        for i, (rel, mode, size, mtime, ident) in enumerate(head["files"]):
            if bad_rel(rel):
                raise FarError("a path that leaves its folder: %r" % rel)
            e = self.holds(unit, rel)
            if e and e[4] == ident:
                if e[1] != mode or e[3] != mtime:
                    self.settle_file(unit, rel, mode, mtime, ident, None)
                elif unit["key"] in self.seen:
                    self.seen[unit["key"]].add(rel)
                continue
            if self.in_place(unit, rel, mode, size, mtime, ident):
                continue
            src = self.seed(unit, rel)
            if src and os.path.getsize(src) == size:
                path = self.clear(unit, rel)
                clone(src, path)
                if file_id(path)[0] == ident:
                    self.settle_file(unit, rel, mode, mtime, ident, None)
                    continue
                remove(path)
            (ask if unit.get("repo") and unit["kind"] == "worktree" else want).append(i)
        if ask:
            blobs = self.blobs(unit["repo"])
            sizes = blobs.sizes([head["files"][i][4] for i in ask])
            for i in ask:
                rel, mode, size, mtime, ident = head["files"][i]
                data = blobs.read(ident) if sizes.get(ident) == size else None
                if data is None:
                    want.append(i)
                    continue
                with open(self.clear(unit, rel), "xb") as f:
                    f.write(data)
                self.settle_file(unit, rel, mode, mtime, ident, None)
        return {"want": sorted(want)}

    def blobs(self, repo):
        if not hasattr(self, "_blobs"):
            self._blobs = {}
        if repo not in self._blobs:
            self._blobs[repo] = gitside.Blobs(repo)
        return self._blobs[repo]

    def put(self, head, payload):
        unit, pos = self.meta["units"][head["key"]], 0
        for rel, mode, size, mtime, ident in head["files"]:
            data = payload[pos:pos + size]
            pos += size
            if blob_id(data) != ident:
                raise FarError("%s arrived with other bytes than were sent" % rel)
            with open(self.clear(unit, rel), "xb") as f:
                f.write(data)
            self.settle_file(unit, rel, mode, mtime, ident, None)
        return {}

    def tree(self, head):
        unit = self.meta["units"][head["key"]]
        for rel in head.get("gone", ()):
            self.forget(unit, rel)
        idx = self.load(unit["key"])
        for rel, mode in head["dirs"]:
            if bad_rel(rel):
                raise FarError("a path that leaves its folder: %r" % rel)
            path = self.staged(unit, rel)
            if not os.path.isdir(path) or os.path.islink(path):
                self.clear(unit, rel)
                os.mkdir(path)
                os.chmod(path, mode | 0o700)
            if idx.get(rel, [None])[0] != ["d", mode]:
                os.chmod(path, mode | 0o700)
                self.note(unit["key"], rel, ["d", mode], "s")
            elif unit["key"] in self.seen:
                self.seen[unit["key"]].add(rel)
        for rel, target in head["links"]:
            if bad_rel(rel):
                raise FarError("a path that leaves its folder: %r" % rel)
            path = self.staged(unit, rel)
            if not os.path.islink(path) or os.readlink(path) != target:
                os.symlink(target, self.clear(unit, rel))
                self.sound.clear()
            self.note(unit["key"], rel, ["l", target], "s")
        return {}

    def forget(self, unit, rel):
        got = self.load(unit["key"]).get(rel)
        if got is None:
            return
        self.note(unit["key"], rel, None)
        path = self.staged(unit, rel)
        if got[0][0] == "d":
            with contextlib.suppress(OSError):
                os.rmdir(path)
        elif got[1] == "s":
            remove(path)

    def begin(self, head):
        unit = self.meta["units"][head["key"]]
        self.here.pop(unit["key"], None)
        if unit["shape"] == "tree":
            os.makedirs(self.staged(unit, ""), mode=0o700, exist_ok=True)
        if head.get("full"):
            self.seen[unit["key"]] = set()
        return {}

    def prune(self, unit):
        """Nothing is staged that is not recorded: a pass that was cut leaves half a file, and a copy that was in place and
        was taken back what a start made in it."""
        idx, top = self.load(unit["key"]), self.staged(unit, "")
        if unit["shape"] != "tree" or not os.path.isdir(top):
            return
        for base, dirs, files in os.walk(top):
            for name in dirs + files:
                rel = os.path.relpath(os.path.join(base, name), top)
                if rel not in idx:
                    remove(os.path.join(base, name))
                    if name in dirs:
                        dirs.remove(name)

    def sweep(self, head):
        """The source has named everything the unit holds: what it did not name is of an earlier pass."""
        unit = self.meta["units"][head["key"]]
        seen = self.seen.pop(unit["key"], None)
        if seen is not None:
            for rel in sorted((r for r in self.load(unit["key"]) if r not in seen), key=lambda r: -r.count("/")):
                self.forget(unit, rel)
        return {}

    def ask(self, head):
        """For each large file, the best this machine already has: [size, grid, anchors]. A proposal: what is built on it
        is read back at the end, unless it is the stage's own."""
        unit, out = self.meta["units"][head["key"]], []
        for rel, size, oid in head["files"]:
            if bad_rel(rel):
                raise FarError("a path that leaves its folder: %r" % rel)
            base = self.best(unit, rel, size, oid)
            self.base[unit["key"], rel] = base
            out.append(base and [base[1][2], base[1][5], anchors_of(base[0], base[1][2])])
        return {"has": out}

    def best(self, unit, rel, size, oid):
        path = self.staged(unit, rel)
        e = self.holds(unit, rel)
        if e and e[5]:
            return path, e, "s"
        if os.path.isfile(path) and not os.path.islink(path) and os.path.getsize(path):   # cut in the middle
            grid, n = grid_of(path)
            return path, ["f", 0, n, 0, grid_id(grid, n), grid, 0, 0], "s"
        here = self.local(unit)
        found = here.found.get(rel)
        if found and found[0] == "f" and found[1].st_size > BLOCK:
            e = here.entry(rel)
            if e[5]:
                return at(unit["path"], rel), e, "p"
        src = self.seed(unit, rel)
        if src and os.path.getsize(src) > BLOCK:
            k = here.known.get(rel)
            st = os.lstat(src)
            if not (k and k[0] == "f" and tells(("f", st), k)):
                ident, grid = file_id(src)
                k = entry_of(st, ident, grid)
            return src, k, "x"
        if oid and unit.get("repo"):
            blobs = self.blobs(unit["repo"])
            if blobs.sizes([oid]).get(oid, 0) > BLOCK:
                path = self.clear(unit, rel)
                with open(path, "xb") as f:
                    blobs.write(oid, f)
                ident, grid = file_id(path)
                return path, entry_of(os.lstat(path), ident, grid), "s"
        return None

    def equal(self, head):
        """The source read a large file and it is what this machine has."""
        unit, rel = self.meta["units"][head["key"]], head["rel"]
        path, e, where = self.base.pop((unit["key"], rel))
        if where == "p" and unit["kind"] not in ("transcript", "record") and stat.S_IMODE(os.lstat(path).st_mode) == head["mode"]:
            remove(self.staged(unit, rel))
            self.note_in_place(unit, rel, e, head["mtime"])
            return {}
        if where != "s":
            clone(path, self.clear(unit, rel))
            if grid_id(*grid_of(self.staged(unit, rel))) != e[4]:
                return {"torn": True}
        self.settle_file(unit, rel, head["mode"], head["mtime"], e[4], e[5])
        return {}

    def open(self, head):
        unit, rel = self.meta["units"][head["key"]], head["rel"]
        base = self.base.pop((unit["key"], rel), None)
        path = self.staged(unit, rel)
        cur = {"unit": unit, "rel": rel, "path": path, "touched": set(), "old": None,
               "whole": bool(base) and base[2] != "s"}
        if head["rebuild"]:
            cur["path"] = os.path.join(unit["stage"], "rebuild")
            os.makedirs(unit["stage"], mode=0o700, exist_ok=True)
            remove(cur["path"])
            cur["old"] = open(base[0], "rb")
            cur["f"] = open(cur["path"], "x+b")
        else:
            if base is None or base[2] != "s":
                self.clear(unit, rel)
                if base:
                    clone(base[0], path)
                    os.chmod(path, 0o600)
                else:
                    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            else:
                os.chmod(path, 0o600)
            cur["f"] = open(path, "r+b")
        self.cur = cur
        return None

    def data(self, head, payload):
        cur, pos = self.cur, head["at"]
        cur["f"].seek(pos)
        cur["f"].write(payload)
        cur["touched"].update(range(pos // BLOCK, (pos + len(payload) - 1) // BLOCK + 1))
        return None

    def keep(self, head):
        cur, pos, n = self.cur, head["at"], head["n"]
        cur["old"].seek(head["from"])
        cur["f"].seek(pos)
        cur["touched"].update(range(pos // BLOCK, (pos + n - 1) // BLOCK + 1))
        while n:
            data = cur["old"].read(min(n, 4 << 20))
            if not data:
                raise FarError("%s: the older copy ended early" % cur["rel"])
            cur["f"].write(data)
            n -= len(data)
        return None

    def close(self, head):
        cur, self.cur = self.cur, None
        f, grid = cur["f"], head["grid"]
        f.truncate(head["size"])
        f.flush()
        for i in range(len(grid)) if cur["whole"] else sorted(cur["touched"]):
            if i < len(grid):
                f.seek(i * BLOCK)
                if block_id(f.read(BLOCK)) != grid[i]:   # one end or the other wrote to it meanwhile: to be sent again
                    f.close()
                    if cur["old"]:
                        cur["old"].close()
                    return {"torn": True}
        f.close()
        if cur["old"]:
            cur["old"].close()
            os.replace(cur["path"], self.clear(cur["unit"], cur["rel"]))
        self.settle_file(cur["unit"], cur["rel"], head["mode"], head["mtime"], grid_id(grid, head["size"]), grid)
        return {}

    # git

    def tips(self, head):
        return {"tips": gitside.tips(mapped(head["repo"]), head["ours"])}

    def pack(self, head, payload):
        if self.packing is None:
            self.packing = gitside.take_pack(mapped(head["repo"]), self.op)
        if payload:
            try:
                self.packing.stdin.write(payload)
            except BrokenPipeError:
                pass   # its last words are read at the end
        if not head.get("end"):
            return None
        p, self.packing = self.packing, None
        with contextlib.suppress(BrokenPipeError):
            p.stdin.close()
        p.stdin = None
        _, err = p.communicate()
        if p.returncode:
            raise FarError("git could not take the commits: %s" % (err.decode("utf-8", "replace").strip().splitlines() or ["?"])[-1])
        return {}

    # the end of the last pass

    def seal(self, head):
        """Everything is here: held against the source's digests, made ready to be put in place, and judged."""
        units, wrong = self.meta["units"], []
        for key, (n, want) in head["digests"].items():
            idx = self.load(key)
            for rel, (e, where) in list(idx.items()):
                if where == "s" and e[0] == "f" and self.holds(units[key], rel) is None:
                    path = self.staged(units[key], rel)
                    if unchanged(path, look_at(path) or ("", None), e):
                        self.settle_file(units[key], rel, e[1], e[3], e[4], e[5])
                    else:
                        wrong.append("%s: the copy of %s was touched" % (key, rel))
            if digest({r: e for r, (e, _) in idx.items()}) != want:
                wrong.append("%s: %d entries there, %d here, or not the same" % (key, n, len(idx)))
        if wrong:
            raise FarError("the copy is not what was sent: " + "; ".join(wrong[:5]))
        for unit in units.values():
            self.prune(unit)
        expect = {"digests": head["digests"], "worktrees": self.placed_here(head)}
        many(self.ready, expect["worktrees"])
        self.flush()
        write_json(os.path.join(self.dir, "expect.json"), expect)
        self.save("sealed")
        self.here = {}
        steps, conflicts, _, _ = self.judged(expect)
        return {"conflicts": conflicts, "steps": sum(len(s) for _, s in steps)}

    def placed_here(self, head):
        return [dict(w, path=mapped(w["path"]), repo=mapped(w["repo"])) for w in head["worktrees"]]

    def warm(self, head):
        """The end of a pass while the session works: the indexes are made ready already, so that after the last one git
        reads only the files that changed since."""
        self.flush()
        for w in self.placed_here(head):
            self.load("wt:" + w["key"]), self.load("git:" + w["key"])
        many(self.warmed, self.placed_here(head))
        return {}

    def warmed(self, w):
        with contextlib.suppress(FarError, Refused, OSError):   # a commit or a file in between: the last pass decides
            self.ready(w)

    def ready(self, w):
        """A worktree's git side, before it is in place: its objects all here, git's links between it and the clone
        written, and its index told of the files as they lie on this disk."""
        tree, own = self.meta["units"]["wt:" + w["key"]], self.meta["units"]["git:" + w["key"]]
        prep = os.path.join(self.dir, "prep", str(own["n"]))
        whole_tree = not lexists(tree["path"])
        top = self.staged(tree, "") if whole_tree else tree["path"]
        # What an earlier pass made ready: these objects are all here (`.keep` holds them), and this index knows `top`.
        told = "%s %s %s\n" % (w["index"], hashlib.sha1(" ".join(w["wants"]).encode()).hexdigest(), top)
        warm = gitside.slurp(at(prep, "told")) == told
        if not warm and not gitside.whole(w["repo"], w["wants"]):
            raise FarError("commits of %s did not all arrive" % w["path"])
        if not warm:
            remove(prep)
            os.makedirs(prep, mode=0o700)
        for rel, (e, where) in self.load(own["key"]).items():
            if e[0] == "f" and ("/" not in rel or rel.startswith("info/")) and not (warm and rel == "index"):
                os.makedirs(os.path.dirname(at(prep, rel)), exist_ok=True)
                shutil.copyfile(self.staged(own, rel) if where == "s" else at(own["path"], rel), at(prep, rel))
        for name, said in (("commondir", w["repo"]), ("gitdir", os.path.join(tree["path"], ".git"))):
            with open(at(prep, name), "w") as f:
                f.write(said + "\n")
        env = {"GIT_DIR": prep, "GIT_WORK_TREE": top}
        if gitside.index_digest(top, env=env) != w["index"]:
            raise FarError("the index of %s is not what was sent" % w["path"])
        if lexists(at(prep, "index")):
            gitside.refresh(top, prep, came=not warm)
        write_text(at(prep, "told"), told)
        if whole_tree:
            write_text(self.staged(tree, ".git"), "gitdir: %s\n" % own["path"])
        if not lexists(own["path"]):
            os.makedirs(self.staged(own, ""), exist_ok=True)
            write_text(self.staged(own, "gitdir"), os.path.join(tree["path"], ".git") + "\n")
            write_text(self.staged(own, "commondir"), "../..\n")

    # judging and placing

    def judged(self, expect):
        """([(unit key, steps)], conflicts, {key: kept}, {key: aside}) of placing everything now."""
        out, conflicts, kept, aside = [], [], {}, {}
        self.here = {}
        for unit in self.order():
            incoming = self.load(unit["key"])
            if unit["shape"] != "files" and not lexists(unit["path"]):
                lost = [rel for rel, (_, where) in incoming.items() if where == "p"]
                if lost:
                    conflicts.append([unit["key"], unit["path"], "went away while the session was being copied"])
                elif incoming or unit["shape"] == "tree":
                    out.append((unit["key"], [["whole", ""]]))
                continue
            here = self.here[unit["key"]] = Here(unit, self.meta["session"])
            steps, bad, held, both = judge(unit, incoming, here)
            for rel, why in bad:
                conflicts.append([unit["key"], at(unit["path"], rel), why])
            if held:
                kept[unit["key"]] = held
            if both:
                aside[unit["key"]] = both
            out.append((unit["key"], steps))
        self.refs = {}
        for w in expect["worktrees"]:
            now = self.refs[w["key"]] = gitside.refs(w["repo"], *w["branches"], *w["side"], *w["remote_refs"])
            for name, why in branch_conflicts(dict(w, session=self.meta["session"]), now):
                conflicts.append(["wt:" + w["key"], name, why])
        return out, conflicts, kept, aside

    def order(self):
        """Clone side first, what makes the session startable last, and a folder before what lies inside it."""
        rank = {"gitdir": 0, "worktree": 1, "job": 8, "record": 9, "transcript": 9}
        units = sorted(self.meta["units"].values(), key=lambda u: (rank.get(u["kind"], 5), u["path"].count("/"), u["n"]))
        out, done_ = [], set()

        def take(u):
            if u["key"] in done_:
                return
            done_.add(u["key"])
            for o in units:
                if o["shape"] == "tree" and (u["path"].startswith(o["path"] + "/") or o["path"] == u["path"]):
                    take(o)
            out.append(u)
        for u in units:
            take(u)
        return out

    def plan_steps(self, expect):
        judged, conflicts, kept, aside = self.judged(expect)
        if conflicts:
            key, path, why = conflicts[0]
            more = " (and %d more like it)" % (len(conflicts) - 1) if len(conflicts) > 1 else ""
            raise Refused("%s %s%s" % (path, why, more))
        ops, units = [], self.meta["units"]
        self.meta["try"] = self.meta.get("try", 0) + 1
        for w in expect["worktrees"]:
            ops += git_steps(w, self.refs[w["key"]], "sminos move " + self.op, [x["path"] for x in expect["worktrees"]])
        for key, steps in judged:
            unit, found = units[key], getattr(self.here.get(key), "found", {})
            made, late = set(), []
            ready = os.path.join(self.dir, "prep", str(unit["n"]), "index")
            index = unit["stage"] + "-index"   # the one made ready, on the filesystem it goes to
            if unit["kind"] == "gitdir" and "index" in self.load(key) and (["whole", ""] in steps or ["put", "index"] in steps):
                os.makedirs(os.path.dirname(index), mode=0o700, exist_ok=True)
                remove(index)
                # With its time: a file that changed in the second its index was written is one git looks into.
                shutil.copy2(ready, index)
            if unit["kind"] == "job" and os.path.isdir(unit["path"]):   # the engine's hand-over of an earlier stop here
                ops += [["swap", None, at(unit["path"], n), self.aside(unit, n), mark(look_at(at(unit["path"], n)))]
                        for n in sorted(os.listdir(unit["path"])) if n.startswith("adopt.json")]
            # Folders on the way that are not here yet: the engine's own are the person's alone.
            private = 0o777 if unit["kind"] in ("worktree", "gitdir", "rerere", "outside") else 0o700

            def folder(path):
                todo = []
                while not os.path.isdir(path) and path not in made:
                    todo.append(path)
                    made.add(path)
                    path = os.path.dirname(path)
                ops.extend(["dir", p, private] for p in reversed(todo))

            # A folder closed to its owner is opened for what changes in it, and has its own permissions again after.
            modes = {s[1]: s[3] for s in steps if s[0] == "chmod"}
            busy = {up for s in steps if s[1] and s[0] != "chmod" for up in ups(s[1])}
            for rel in sorted(busy, key=len):
                stood = found.get(rel)
                if stood and stood[0] == "d" and stood[1] & 0o700 != 0o700:
                    ops.append(["chmod", at(unit["path"], rel), stood[1], stood[1] | 0o700])
                    late.append(["chmod", at(unit["path"], rel), stood[1] | 0o700, modes.pop(rel, stood[1])])
            for step in steps:
                rel = step[1]
                final = at(unit["path"], rel)
                if step[0] == "whole":
                    folder(os.path.dirname(final))
                    ops.append(["swap", self.staged(unit, ""), final, None, None])
                    if unit.get("mode"):
                        ops.append(["mode", final, unit["mode"]])
                    ops += [["mode", at(final, r), e[1]] for r, (e, _) in self.load(key).items()
                            if e[0] == "d" and e[1] & 0o700 != 0o700]
                elif step[0] == "mkdir":
                    made.add(final)
                    mode = self.load(key)[rel][0][1]
                    ops.append(["dir", final, mode | 0o700, True])
                    if mode & 0o700 != 0o700:
                        late.append(["mode", final, mode])
                elif step[0] == "rmdir":
                    ops.append(["rmdir", final, found[rel][1] | (0o700 if rel in busy else 0)])
                elif step[0] == "chmod":
                    if rel in modes:
                        late.append(["chmod", final, step[2], step[3]])
                elif step[0] == "time":
                    ops.append(["time", final, step[2], step[3]])
                elif step[0] == "drop":
                    ops.append(["swap", None, final, self.aside(unit, rel), mark(found[rel])])
                else:
                    src = index if unit["kind"] == "gitdir" and rel == "index" else self.staged(unit, rel)
                    stood = found.get(rel)
                    if stood and stood[0] == "d":   # taken away by the step before
                        stood = None
                    folder(os.path.dirname(final))
                    ops.append(["swap", src, final, self.aside(unit, rel) if stood else None, mark(stood)])
            if unit["kind"] == "gitdir" and steps == [["whole", ""]] and "index" in self.load(key):
                ops.append(["swap", index, unit["path"] + "/index", self.aside(unit, "index"), mark(look_at(self.staged(unit, "index")))])
            ops += late
        spare = [[self.aside(units[k], r), at(units[k]["path"], r), self.kept_at(at(units[k]["path"], r))]
                 for k, rels in aside.items() for r in rels]
        # What lies in the session's folders here beside the files that are the copy's already: more than that is a start's.
        was = {key: sorted(r for r in self.here[key].found if self.load(key).get(r, [None, None])[1] != "p")
               for key, unit in units.items() if unit["kind"] == "folder" and key in self.here}
        # And what stays in a worktree beside the copy, by the judging: anything more, `verify` cannot explain.
        stays = {}
        for key, steps in judged:
            if units[key]["rule"] == "strict" and key in self.here:
                gone = {s[1] for s in steps if s[0] in ("drop", "rmdir")}
                stays[key] = sorted(set(self.here[key].found) - set(self.load(key)) - gone)
        return {"ops": ops, "kept": kept, "spare": spare, "was": was, "stays": stays, "set": []}

    def kept_at(self, path):
        path = os.path.join(kept_root(self.op), str(self.meta.get("try", 0))) + path
        while lexists(path):
            path += "~"
        return path

    def keeping(self, named, to):
        """Written down before it is there: `to` is what was at `named`."""
        os.makedirs(os.path.dirname(to), mode=0o700, exist_ok=True)
        names = os.path.join(kept_root(self.op), "list")
        cut = os.path.exists(names) and os.path.getsize(names) and not tail_is_whole(names)
        with open(names, "a", encoding="utf-8") as f:
            f.write(("\n" if cut else "") + json.dumps([named, to]) + "\n")
        return to

    def set_aside(self, named, path):
        """What lies at `path` and belongs at `named`, kept for whoever made it."""
        now, to = look_at(path), self.keeping(named, self.kept_at(named))
        closed = now and now[0] == "d" and now[1] & 0o700 != 0o700
        if closed:   # a folder must be open to its owner to be moved
            os.chmod(path, now[1] | 0o700)
        shutil.move(path, to)
        if closed:
            os.chmod(to, now[1])

    def all_kept(self):
        """[[where it was, where it is]] of everything this move keeps for somebody, a folder that is new in one row."""
        out = {}
        with contextlib.suppress(FileNotFoundError):
            with open(os.path.join(kept_root(self.op), "list"), encoding="utf-8") as f:
                for line in f:
                    with contextlib.suppress(ValueError):
                        named, to = json.loads(line)
                        if lexists(to):
                            out[to] = named
        return sorted([named, to] for to, named in out.items())

    def salvage(self, was):
        """What came is in the stage again. What a start made of it or beside it is no part of the copy, and is kept."""
        for key, unit in self.meta["units"].items():
            idx = self.load(key)
            if unit["shape"] == "tree":
                top = look_at(self.staged(unit, ""))
                if top and top[0] != "d":   # something else took the folder's place: kept as it is, and not followed
                    self.set_aside(unit["path"], self.staged(unit, ""))
                    for rel in list(idx):
                        self.note(key, rel, None)
                elif top:
                    self.beside(unit, idx)
            for rel, found in walk(unit, self.staged(unit, "")).items():
                if rel not in idx:
                    continue
                e, where = idx[rel]
                path = self.staged(unit, rel)
                if found[0] == e[0] == "d" or where == "s" and tells(found, e):
                    continue
                if where == "s" and unchanged(path, found, e):   # the renames there and back moved its change time
                    self.settle_file(unit, rel, e[1], e[3], e[4], e[5])
                    continue
                self.set_aside(at(unit["path"], rel), path)
                self.note(key, rel, None)
            if key in was:
                self.cut_back(unit, idx, set(was[key]))
            if unit["kind"] == "gitdir" and lexists(unit["stage"] + "-index"):
                self.staged_since(unit)
        self.end()

    def clear_way(self, path, stood):
        """A link or a file that took the place of a folder above `path`, in a unit of the move, is kept as it is: a step is
        not undone through it. False where it is what `stood` there, {path: where it was moved to}, and is back: then the
        step is undone already."""
        for unit in self.meta["units"].values():
            if unit["shape"] == "tree" and unit["rule"] != "theirs" and path.startswith(unit["path"] + "/"):
                rel = os.path.relpath(path, unit["path"])
                for up in [""] + sorted(ups(rel)):
                    spot = at(unit["path"], up)
                    if (look_at(spot) or "d")[0] != "d":
                        if spot in stood and not lexists(stood[spot]):
                            return False
                        self.set_aside(spot, spot)
        return True

    def beside(self, unit, idx):
        """Everything in the stage of a folder that the copy did not bring, what a copy would pass over included: a
        worktree made in it, a log. Not kept: the mover's own links, and a process's file or lock."""
        top = self.staged(unit, "")
        own = {"worktree": (".git",), "gitdir": ("gitdir", "commondir")}.get(unit["kind"], ())
        proper = set()
        for rel in [""] + sorted(rel for rel, (e, _) in idx.items() if e[0] == "d"):   # each after the one it is in
            now = look_at(at(top, rel)) if not rel or os.path.dirname(rel) in proper else None
            if now and now[0] == "d":
                proper.add(rel)
                if now[1] & 0o700 != 0o700:   # a folder of the copy's that was closed meanwhile
                    os.chmod(at(top, rel), now[1] | 0o700)

        def closed(e):
            raise e
        for base, dirs, files in os.walk(top, onerror=closed):
            for name in dirs + files:
                path = os.path.join(base, name)
                rel, found = os.path.relpath(path, top), look_at(path)
                if rel in idx or rel in own or found is None:
                    continue
                if found[0] == "d":
                    dirs.remove(name)
                    if holds_any(path):
                        self.set_aside(at(unit["path"], rel), path)
                elif found[0] == "l" or stat.S_ISREG(found[1].st_mode) and not (
                        name.endswith(".pid") and names_pid(path) or name.endswith(".lock") and not found[1].st_size
                        or unit["kind"] == "job" and base == top and name.startswith("adopt.json")):
                    self.set_aside(at(unit["path"], rel), path)

    def staged_since(self, unit):
        """The index that was in place, kept where it says other than what came: it may name what no file holds."""
        path = unit["stage"] + "-index"
        said = [w["index"] for w in self.record("expect.json")["worktrees"] if "git:" + w["key"] == unit["key"]]
        with contextlib.suppress(Refused):
            env = {"GIT_DIR": unit["repo"], "GIT_WORK_TREE": unit["repo"], "GIT_INDEX_FILE": path}
            if gitside.index_digest(unit["repo"], env=env) in said:
                return
        self.set_aside(at(unit["path"], "index"), path)

    def cut_back(self, unit, idx, was):
        """The conversation's files that stood here already, equal to what came, and that a start wrote on or added to. One
        it only wrote on ends where it did. Another goes, whole: the other machine has what it was."""
        root = look_at(unit["path"])
        for rel, found in walk(unit, unit["path"]).items() if root and root[0] == "d" else ():
            e, where = idx.get(rel, (None, None))
            path = at(unit["path"], rel)
            if found[0] == "d" or rel in was or not spoken(unit, rel) or where == "p" and unchanged(path, found, e):
                continue
            if where == "p" and e[0] == found[0] == "f" and found[1].st_size > e[2] and start_id(path, e[2]) == e[4]:
                clone(path, self.keeping(path, self.kept_at(path)))
                os.truncate(path, e[2])
                os.utime(path, ns=(time.time_ns(), e[3]))
            else:
                self.set_aside(path, path)

    def end(self):
        for b in getattr(self, "_blobs", {}).values():
            b.close()
        for log in self.logs.values():
            log.close()
        self.logs = {}


def ups(rel):
    """The folders above a path under a unit's root."""
    while "/" in rel:
        rel = rel.rsplit("/", 1)[0]
        yield rel


def holds_any(path, but=None):
    """Whether anything lies under a folder besides `but`, or may: what cannot be looked through counts."""
    bad = []
    return any(any(os.path.join(base, n) != but for n in files) or any(os.path.islink(os.path.join(base, d)) for d in dirs)
               for base, dirs, files in os.walk(path, onerror=bad.append)) or bool(bad)


def kept_root(op):
    return os.path.join(state_root(), "moves", "kept", op)


def many(what, items):
    """`what` of each, four at a time: most of it is waiting for git."""
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(what, items))


def tail_is_whole(path):
    with open(path, "rb") as f:
        f.seek(-1, 2)
        return f.read(1) == b"\n"


def write_text(path, said):
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(said)


# --------------------------------------------------------- worktrees at this end

def fit_worktree(unit):
    """What this machine's clone adds to a worktree's units: the folder that stands for it there, and the worktrees of
    others that lie inside it."""
    common, top = unit["repo"], unit["top"]
    if not os.path.isdir(common):
        return
    if unit["kind"] == "gitdir":
        name = gitside.admin_of(common, top)
        if name is None:
            base = name = os.path.basename(unit["path"])
            n = 0
            while lexists(os.path.join(common, "worktrees", name)):
                n += 1
                name = "%s%d" % (base, n)
        unit["path"] = os.path.join(common, "worktrees", name)
    elif os.path.isdir(top):
        inside = [os.path.relpath(w["path"], top) for w in gitside.worktrees(common) if w["path"].startswith(top + "/")]
        unit["except"] = sorted(set(unit.get("except", [])) | set(inside))


def branch_conflicts(w, now):
    """Branches of the worktree this clone has elsewhere: [(name, why)]. One that is where a move left it is not one, nor
    one that is only behind, which goes on to where the worktree is. `now`: the clone's refs."""
    out, known = [], known_git(w["path"], w["session"]).get("branches") or {}
    for name, oid in w["branches"].items():
        have = now.get(name)
        if have and have != oid and have != known.get(name) and not gitside.is_only_behind(w["repo"], name, have, oid):
            out.append([name, "is at %s in this clone and at %s in the other" % (have[:9], oid[:9])])
    own = gitside.admin_of(w["repo"], w["path"])
    used = gitside.occupied(w["repo"], own and os.path.join(w["repo"], "worktrees", own))
    moving = [name for name, oid in w["branches"].items() if now.get(name) != oid]
    return out + [[name, "is checked out at %s" % used[name]] for name in dict.fromkeys(w["reserved"] + moving) if name in used]


def git_steps(w, now, by, places):
    """The steps on the clone itself: branches, what it says of their upstreams, and what it knows of the remote. A ref's
    names the move, `by`, as the ref's own log will, and the worktrees that move with it."""
    ops, repo = [], w["repo"]
    remotes = set(gitside.text(repo, "remote").splitlines())
    for name, oid in w["branches"].items():
        if now.get(name) != oid:
            ops.append(["ref", repo, name, oid, now.get(name), by, places])
    for name, oid in w["side"].items():
        if name not in now:
            ops.append(["ref", repo, name, oid, None, by, places])
    for name, oid in w["remote_refs"].items():
        have = now.get(name)
        if name.split("/")[2] in remotes and have != oid and (have is None or gitside.is_ancestor(repo, have, oid)):
            ops.append(["ref", repo, name, oid, have, by, places])
    for name, said in w["upstream"].items():
        if name in now or said.get("remote", ".") not in remotes | {"."}:
            continue
        for key, value in said.items():
            ops.append(["config", repo, "branch.%s.%s" % (name[len("refs/heads/"):], key), value, name])
    if w.get("own_settings"):
        ops.append(["config", repo, "extensions.worktreeConfig", "true", None])
    return [op[:4] + [gitside.setting(repo, op[2]), op[4], places] if op[0] == "config" else op for op in ops
            if op[0] != "config" or gitside.setting(repo, op[2]) != op[3]]


def moved_ref(repo, name, by):
    """Whether the last to move this ref was the move `by`: an equal commit may be anybody's."""
    said = gitside.git(repo, "reflog", "show", "-n1", "--format=%gs", name, "--", ok=(0, 128))
    return os.fsdecode(said).strip() == by


def free(repo, name, places):
    """Whether no checkout but those of the move is on a branch, or will go back to it."""
    return gitside.occupied(repo).get(name, places[0]) in places


# ------------------------------------------------------------------ the steps

def do(op):
    """One step. A crash may lie between the judging and this, so what is moved out of the way is looked at again, before
    and after: returns its mark where it lies then."""
    kind = op[0]
    if kind == "swap":
        _, src, final, before, was = op
        if src is not None and not lexists(src):
            return   # done before a crash
        moved = None
        if before and not lexists(before):
            os.makedirs(os.path.dirname(before), mode=0o700, exist_ok=True)
            if mark(look_at(final)) != was:
                raise Refused("%s changed while the session was being put in place" % final)
            os.rename(final, before)
            moved = mark(look_at(before))
            if moved is None or moved[:4] != was[:4]:   # the rename itself moves the change time
                raise Refused("%s changed while the session was being put in place" % final)
        if src is not None:
            try:
                rename_new(src, final)
            except FileExistsError:
                raise Refused("%s appeared while the session was being put in place" % final)
        return moved
    elif kind == "dir":
        os.makedirs(op[1], op[2], exist_ok=True)
        if len(op) > 3:
            os.chmod(op[1], op[2])
    elif kind == "rmdir":
        with contextlib.suppress(OSError):
            os.rmdir(op[1])
    elif kind == "time":
        now = os.lstat(op[1]).st_mtime_ns
        if now not in op[2:]:
            raise Refused("%s changed while the session was being put in place" % op[1])
        os.utime(op[1], ns=(time.time_ns(), op[3]))
    elif kind == "mode":
        os.chmod(op[1], op[2])
    elif kind == "ref":
        _, repo, name, new, old, by, _ = op
        if gitside.refs(repo, name).get(name) != new:
            if name.startswith("refs/heads/") and not free(repo, name, op[6]):
                raise Refused("%s was checked out elsewhere here while the session was being put in place" % name)
            gitside.git(repo, "update-ref", "--create-reflog", "-m", by, name, new, old or "0" * len(new))
    elif kind == "chmod":
        with contextlib.suppress(FileNotFoundError):
            if stat.S_IMODE(os.lstat(op[1]).st_mode) == op[2]:
                os.chmod(op[1], op[3])
    elif kind == "config":
        if gitside.setting(op[1], op[2]) == op[4]:
            gitside.git(op[1], "config", "--local", op[2], op[3])


def undo(op, aside):
    """`aside(named, path)` keeps what took a place in the middle of a step and is nobody's we know."""
    kind = op[0]
    if kind == "swap":
        _, src, final, before, _ = op
        if before and src is not None and not lexists(src) and not lexists(before):
            return   # what stood there is back already
        if src is not None and lexists(final) and not lexists(src):
            os.makedirs(os.path.dirname(src), mode=0o700, exist_ok=True)
            os.rename(final, src)
        if before and lexists(before):
            if lexists(final):
                aside(final, final)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            os.rename(before, final)
    elif kind == "dir":
        with contextlib.suppress(OSError):
            os.rmdir(op[1])
    elif kind == "rmdir":
        if not lexists(op[1]):
            os.makedirs(op[1])
            os.chmod(op[1], op[2])
    elif kind == "time":
        with contextlib.suppress(FileNotFoundError):
            if os.lstat(op[1]).st_mtime_ns == op[3]:
                os.utime(op[1], ns=(time.time_ns(), op[2]))
    elif kind == "mode":
        with contextlib.suppress(FileNotFoundError):
            if not os.path.islink(op[1]):
                os.chmod(op[1], op[2] | 0o700)
    elif kind == "ref":
        # Only what this move did, and what nobody took up since: another checkout may be on the branch by now.
        _, repo, name, new, old, by, places = op
        if gitside.refs(repo, name).get(name) == new and moved_ref(repo, name, by) and free(repo, name, places):
            if old:
                gitside.git(repo, "update-ref", "-m", "sminos move undone", name, old, new)
            else:
                gitside.git(repo, "update-ref", "-d", name, new)
    elif kind == "chmod":
        with contextlib.suppress(FileNotFoundError):
            if stat.S_IMODE(os.lstat(op[1]).st_mode) == op[3] and not os.path.islink(op[1]):
                os.chmod(op[1], op[2])
    elif kind == "config":
        # A branch another checkout is on by now keeps what was set of it.
        if gitside.setting(op[1], op[2]) == op[3] and (op[5] is None or free(op[1], op[5], op[6])):
            if op[4] is None:
                gitside.git(op[1], "config", "--local", "--unset", op[2], ok=(0, 5))
            else:
                gitside.git(op[1], "config", "--local", op[2], op[4])


def held(op):
    return Lock(os.path.join(cargo_dir(op), "lock"))


def place(op):
    """Everything of the move put where it belongs, or nothing. Repeatable; Refused, with nothing changed, where what
    stands there is not the mover's to replace."""
    with held(op):
        l = Landing(op)
        state, path = l.meta["state"], os.path.join(l.dir, "place.json")
        if state == "placed":
            return done(l)
        if state not in ("sealed", "placing"):
            raise Refused("the cargo of this move is not complete here (%s)" % state)
        if state == "sealed":
            try:
                steps = l.plan_steps(l.record("expect.json"))
                keep_fresh(l)
                with open(os.path.join(l.dir, "reserve"), "wb") as f:
                    f.write(b"." * RESERVE)
                write_json(path, steps)
                l.save("placing")
            except OSError as e:
                remove(os.path.join(l.dir, "reserve"))
                raise Refused("the session could not be put in place here, and nothing was changed: %s" % e)
        steps = l.record("place.json")
        if steps.get("undone"):   # cut while it was taken back
            unplace(l)
            raise Refused("this placing was taken back already: it wants another last pass")
        try:
            steps["moved"] = {}
            for i, step in enumerate(steps["ops"]):
                if step[0] == "config" and i not in steps["set"] and gitside.setting(step[1], step[2]) == step[4]:
                    steps["set"].append(i)   # before it is: an equal value somebody else set is not the move's to take back
                    write_json(path, steps)
                moved = do(step)
                if moved:
                    steps["moved"][step[3]] = moved
            for before, final, spare in steps["spare"]:
                if not lexists(spare):
                    l.keeping(final, spare)
                    if os.path.islink(before):
                        os.symlink(os.readlink(before), spare)
                    else:
                        clone(before, spare + ".part")
                        os.replace(spare + ".part", spare)
            write_json(path, steps)
        except (OSError, Refused) as e:
            unplace(l)
            raise Refused("the session could not be put in place here, and nothing was changed: %s" % e)
        many(lambda w: gitside.refresh(w["path"]), l.record("expect.json")["worktrees"])
        os.sync()
        l.save("placed")
        remove(os.path.join(l.dir, "reserve"))
        return done(l)


def done(l):
    steps = l.record("place.json")
    return {"placed": True, "steps": len(steps["ops"]),
            "kept": [at(l.meta["units"][k]["path"], r) for k, rels in steps["kept"].items() for r in rels],
            "aside": [[path, spare] for _, path, spare in steps["spare"]]}


def keep_fresh(l):
    """The conversation and the job record as they came, for a start that has to be made a second time."""
    for unit in l.meta["units"].values():
        if unit["kind"] in ("transcript", "record"):
            for rel, (e, where) in l.load(unit["key"]).items():
                if e[0] != "f":
                    continue
                dst = os.path.join(l.dir, "fresh", str(unit["n"]), rel or "x")
                os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
                remove(dst)
                clone(l.staged(unit, rel) if where == "s" else at(unit["path"], rel), dst)
                l.dress(dst, e[1], e[3])


def fresh(op):
    """The conversation and the job record put in place again as they came, whatever a start made of them."""
    with held(op):
        l, out = Landing(op), []
        if l.meta["state"] != "placed":
            raise Refused("the session is not in place here (%s)" % l.meta["state"])
        for unit in l.meta["units"].values():
            if unit["kind"] in ("transcript", "record"):
                for rel, (e, _) in l.load(unit["key"]).items():
                    src, final = os.path.join(l.dir, "fresh", str(unit["n"]), rel or "x"), at(unit["path"], rel)
                    if e[0] == "f":
                        tmp = os.path.join(unit["stage"], "again")
                        os.makedirs(unit["stage"], mode=0o700, exist_ok=True)
                        remove(tmp)
                        clone(src, tmp)
                        l.dress(tmp, e[1], e[3])
                        os.replace(tmp, final)
                        out.append(final)
        return {"fresh": out}


def unplace(l):
    """What stood here is back, what came is in the stage again, and the next pass names everything afresh: a start may
    have changed what came. Every step is tried, on a full disk too; where one fails, all of it can be made again."""
    steps, failed = l.record("place.json"), []
    remove(os.path.join(l.dir, "reserve"))
    l.meta["gen"] = secrets.token_hex(8)
    with contextlib.suppress(OSError):
        l.save("placing")
    for _, _, spare in [] if steps.get("undone") else steps["spare"]:
        remove(spare)   # a copy: the thing itself goes back to its place
    stood = {step[2]: step[3] for step in steps["ops"] if step[0] == "swap" and step[3]}
    for i, step in reversed([] if steps.get("undone") else list(enumerate(steps["ops"]))):
        if step[0] == "config" and i not in steps["set"]:
            continue
        try:
            if step[0] in ("ref", "config") or l.clear_way(step[2] if step[0] == "swap" else step[1], stood):
                undo(step, l.set_aside)
        except (OSError, Refused) as e:
            failed.append(str(e))
    try:
        if not failed:
            # Written down before anything leaves the stage: a step is told undone by what lies there.
            write_json(os.path.join(l.dir, "place.json"), dict(steps, undone=True))
            l.salvage(steps["was"])
            if lexists(kept_root(l.op)) and not holds_any(kept_root(l.op), os.path.join(kept_root(l.op), "list")):
                remove(kept_root(l.op))
            l.save("back")
    except (OSError, Refused) as e:
        failed.append(str(e))
    if failed:
        raise Refused("what was put in place here is not all taken back yet, and has to be again: %s" % failed[0])
    for name in ("place.json", "fresh", "known"):
        remove(os.path.join(l.dir, name))


def take_back(op):
    """Whatever `place` put down is off its place again and what stood there is back. Repeatable, and nothing to do
    where the placing never began. The cargo stays, for the next try. `aside`: [[path, where it is]] of what a start had
    made or changed, and of anything else that was in the way."""
    if not any(lexists(os.path.join(cargo_dir(op), name)) for name in ("meta.json", "place.json")):
        return {"back": False, "aside": []}
    with held(op):
        l = Landing(op)
        if l.meta["state"] in ("recorded", "settled"):
            raise Refused("the session lives here since that move")
        did = l.meta["state"] in ("placing", "placed")
        if did:
            unplace(l)
        elif l.meta["state"] != "back":
            l.save("back")
        for repo in {u["repo"] for u in l.meta["units"].values() if u.get("repo")}:
            gitside.drop_keeps(repo, op)
        return {"back": did, "aside": l.all_kept()}


def verify(op):
    """Whether what is in place equals what the source's last pass read: {equal, differences, outside, notes}, `outside`
    being those of the differences that lie in its worktrees and the folders outside its own. Called before anything runs on it; an entry whose stat is as it landed is not read again."""
    l = Landing(op)
    if l.meta["state"] != "placed":
        raise Refused("the session is not in place here (%s)" % l.meta["state"])
    expect, steps = l.record("expect.json"), l.record("place.json")
    kept, wrong, outside = steps["kept"], [], []
    notes = [[path, "was changed at both ends: this machine's is kept at %s" % spare] for _, path, spare in steps["spare"]]
    for key, unit in l.meta["units"].items():
        before = len(wrong)
        unread = []
        idx, found, held_here, known = l.load(key), walk(unit, unit["path"], unread), set(kept.get(key, ())), {}
        wrong += [[at(unit["path"], rel), "cannot be looked at"] for rel in unread if unit["rule"] != "theirs"]
        if digest({r: e for r, (e, _) in idx.items()}) != expect["digests"][key][1]:
            wrong.append([unit["path"], "the record of what came is not the source's"])
        for rel, (e, _) in idx.items():
            if rel in held_here and e[0] == "d":
                notes.append([at(unit["path"], rel), "keeps the permissions it has here"])
                continue
            if rel in held_here:
                notes.append([at(unit["path"], rel), "is this machine's own, newer than what came"])
                continue
            now, known[rel] = found.get(rel), e
            if now is None:
                wrong.append([at(unit["path"], rel), "is missing"])
            elif e[0] == "d":
                if now[0] != "d":
                    wrong.append([at(unit["path"], rel), "is no folder"])
                elif (now[1] ^ e[1]) & 0o777:
                    wrong.append([at(unit["path"], rel), "has other permissions"])
            elif tells(now, e):
                pass
            elif now[0] != e[0]:
                wrong.append([at(unit["path"], rel), "is something else"])
            elif unit["kind"] == "gitdir" and rel == "index":
                pass   # held against the source's below, by what it says
            elif e[0] == "l" or stat.S_IMODE(now[1].st_mode) != e[1] or now[1].st_size != e[2] or file_id(at(unit["path"], rel))[0] != e[4]:
                wrong.append([at(unit["path"], rel), "is not what was sent"])
            else:
                known[rel] = entry_of(now[1], e[4], e[5])
        write_json(os.path.join(l.dir, "known", "%d.json" % unit["n"]), known)
        root = look_at(unit["path"]) if unit["shape"] == "tree" and unit.get("mode") and "" not in held_here else None
        if root and root[0] == "d" and (root[1] ^ unit["mode"]) & 0o777:
            wrong.append([unit["path"], "has other permissions"])
        if unit["rule"] == "strict":
            more = {rel for rel, now in found.items() if now[0] != "d" and rel not in idx} - set(steps["stays"].get(key, ()))
            more -= set(gitside.IDLE) if unit["kind"] == "gitdir" else gitside.ignored(unit["path"], sorted(more))
            wrong += [[at(unit["path"], rel), "is there, and neither came nor was there before"] for rel in sorted(more)]
        if unit["kind"] in ("worktree", "gitdir", "outside"):
            outside += wrong[before:]
    for w, (more, said) in zip(expect["worktrees"], many(compare_git, expect["worktrees"])):
        wrong += [[w["path"], x] for x in more]
        outside += [[w["path"], x] for x in more]
        notes += [[w["path"], x] for x in said]
    return {"equal": not wrong, "differences": wrong[:200], "outside": outside[:200], "notes": notes}


def compare_git(w):
    wrong, notes, top = [], [], w["path"]
    try:
        spot = gitside.locate(top)
        if not spot or spot["common"] != real(w["repo"]):
            return ["is no worktree of %s" % w["repo"]], []
        head = (gitside.slurp(os.path.join(spot["gitdir"], "HEAD")) or "").strip()
        if head != w["head"]:
            wrong.append("HEAD is %r, there %r" % (head, w["head"]))
        now = gitside.refs(w["repo"], *w["branches"])
        for name, oid in w["branches"].items():
            if now.get(name) != oid:
                wrong.append("%s is at %s, there at %s" % (name, now.get(name), oid))
        if gitside.index_digest(top) != w["index"]:
            wrong.append("what is staged differs")
        if w["status"]:
            tracked, untracked = gitside.status(top)
            if tracked != w["status"][0]:
                odd = sorted(set(tracked) ^ set(w["status"][0]))
                wrong.append("git status differs: %s" % "; ".join(odd[:5]))
            if untracked != w["status"][1]:
                notes.append("git's ignore rules differ: untracked here %d, there %d" % (len(untracked), len(w["status"][1])))
    except Refused as e:
        wrong.append(str(e))
    return wrong, notes


def settle(op, remote=None):
    """After the commit: what the move put down is recorded, what it no longer needs is let go. `remote` is
    {name, host}: the other machine, whose clones become remotes of this one's."""
    with held(op):
        l = Landing(op)
        if l.meta["state"] == "settled":
            return {"settled": True, "remotes": l.meta["remotes"], "aside": l.all_kept()}
        if l.meta["state"] == "recorded":   # cut while it cleared away
            return cleared(l)
        if l.meta["state"] != "placed":
            raise Refused("the session is not in place here (%s)" % l.meta["state"])
        expect, kept = l.record("expect.json"), l.record("place.json")["kept"]
        git = {w["path"]: git_record(w) for w in expect["worktrees"]}
        for key, unit in l.meta["units"].items():
            skip, known = set(kept.get(key, ())), told(os.path.join(l.dir, "known", "%d.json" % unit["n"]))
            keep_known(unit, known or {r: e for r, (e, _) in l.load(key).items() if r not in skip}, "put", op, l.meta["session"],
                       git.get(unit.get("top")))
        # Something may have gone on writing to a file that was moved out of the way: that is somebody's.
        steps = l.record("place.json")
        for step in steps["ops"]:
            if step[0] != "swap" or not step[3] or not lexists(step[3]):
                continue
            # Moved before a crash, its mark there was not written down: what was judged is all there is to go by.
            now, then = mark(look_at(step[3])), steps["moved"].get(step[3])
            if now != then if then else now[:4] != step[4][:4]:
                l.set_aside(step[2], step[3])
        for repo in sorted({w["repo"] for w in expect["worktrees"]}):
            gitside.drop_keeps(repo, op)
        l.meta["remotes"] = add_remotes([(w["repo"], w["repo_there"]) for w in expect["worktrees"]], remote)
        l.save("recorded")
        return cleared(l)


def cleared(l):
    l.end()
    for unit in l.meta["units"].values():
        clear_stage(unit)
    for name in ("stage", "prep", "fresh", "index", "known"):
        remove(os.path.join(l.dir, name))
    l.save("settled")
    return {"settled": True, "remotes": l.meta["remotes"], "aside": l.all_kept()}


def clear_stage(unit):
    remove(unit["stage"])
    remove(unit["stage"] + "-before")
    remove(unit["stage"] + "-index")
    parent = os.path.dirname(unit["stage"])
    if os.path.basename(parent).startswith(".sminos-move-"):   # on another filesystem than the state root
        with contextlib.suppress(OSError):
            os.rmdir(parent)


def git_record(w):
    return {"branches": w["branches"], "index": w["index"], "head": w["head"], "repo": w["repo"]}


def add_remotes(repos, remote):
    """[[clone, name, url]] of the other machine's clones, `repos` being (clone here, clone there)."""
    out = []
    for here, there in sorted(set(repos)) if remote else []:
        url = "%s:%s" % (remote["host"], gitside.checkout_of(there))
        try:
            out.append([here, gitside.remote_name(remote["name"]), gitside.add_remote(here, remote["name"], url)])
        except Refused as e:   # a convenience: the session does without
            out.append([here, gitside.remote_name(remote["name"]), "not added: %s" % e])
    return out


def clean(op):
    """The cargo of a move that is over, gone from this machine."""
    d = cargo_dir(op)
    name = os.path.join(d, "meta.json")
    if read_json(name) is None:
        return {"cleaned": False}
    with held(op):
        meta = read_json(name)
        if meta is None:   # a next try took it over meanwhile
            return {"cleaned": False}
        if meta["state"] in ("placing", "placed"):
            raise Refused("the move is not over: its cargo is %s" % meta["state"])
        for unit in meta["units"].values():
            clear_stage(unit)
        remove(name)   # so that none takes over what is going
    remove(d)
    return {"cleaned": True}


def clean_kept(op):
    """What the move keeps for somebody, gone by a person's word."""
    cargo_dir(op)
    remove(kept_root(op))


# ------------------------------------------------- what the source may ask first

def look(head):
    """What this machine has where the session's things would go. Changes nothing."""
    out = {"units": {}, "free": {}, "worktrees": {}, "system": system()}

    def device(folder):
        name, st = str(os.stat(folder).st_dev), os.statvfs(folder)
        out["free"][name] = st.f_bavail * st.f_frsize
        return name
    for u in head["units"]:
        unit = dict(u, path=mapped(u["path"]), repo=mapped(u.get("repo") or ""), top=mapped(u.get("top") or ""))
        if unit["kind"] in ("worktree", "gitdir"):
            fit_worktree(unit)
        near = nearest(unit["path"])
        said = out["units"][u["key"]] = {"path": unit["path"], "device": device(near), "folds": folds(near),
                                         "writable": os.access(near, os.W_OK | os.X_OK)}
        here = Here(unit, head["session"])
        said["there"] = bool(here.found or here.other) or here.there and unit["shape"] != "files"
        said["closed"] = [] if unit["rule"] == "theirs" else here.unread
        said["odd"] = here.odd and unit["rule"] != "theirs"
        said["known"] = here.rec is not None
        said["others"] = here.rec is None and (known_of(unit) or {}).get("side") == "put"
        if said["there"] and (here.rec is not None or unit["rule"] != "strict"):
            drift, said["barriers"] = here.obstacles()
            said["drift"] = {}
            for rel, what in drift.items():
                found, base = here.found.get(rel), here.known.get(rel)
                if rel in here.loose and not (found and found[0] == "d" and unit["rule"] == "own"):
                    continue
                now = found and (["f", found[1].st_size, stat.S_IMODE(found[1].st_mode)] if found[0] == "f" else list(found))
                # A file's mode counts too (same). An older source asked for just its id.
                said["drift"][rel] = [what, base[:5] if base and head.get("typed") else id_of(base), now]
    for w in head["worktrees"]:
        repo, path = mapped(w["repo"]), mapped(w["path"])
        said = out["worktrees"][w["key"]] = {"clone": os.path.isdir(repo)}
        if not said["clone"]:
            continue
        said["device"] = device(repo)
        said["tips"] = gitside.tips(repo, w["tips"])
        said["shallow"] = os.path.exists(os.path.join(repo, "shallow"))
        now = gitside.refs(repo, *w["branches"])
        said["conflicts"] = branch_conflicts(dict(w, repo=repo, path=path, session=head["session"]), now)
        # Whether a branch is only behind can the source alone tell, while its commits are not here.
        said["at"] = {name: oid for name, oid in now.items() if not gitside.git(repo, "symbolic-ref", "-q", name, ok=(0, 1))}
        said["registered"] = gitside.admin_of(repo, path) if not lexists(path) else None
    for path in head.get("checkouts", ()):
        spot = gitside.locate(mapped(path)) if os.path.isdir(mapped(path)) else None
        if spot:
            out.setdefault("checkouts", {})[path] = main_state(spot["top"])
    out["held"] = copied_of(head["session"])
    return out


def ids(head):
    """{key: {rel: id}} of files here, read: for the few where a size alone does not say whether they are the same."""
    out = {}
    for key, (path, rels) in head["files"].items():
        said = out[key] = {}
        for rel in rels:
            with contextlib.suppress(OSError):
                if not bad_rel(rel):
                    said[rel] = file_id(at(mapped(path), rel))[0]
    return {"ids": out}


def id_of(entry):
    return entry and (entry[4] if entry[0] == "f" else entry[1])


def main_state(top):
    """What a main checkout, which is not carried, is at: {commit, branch, changed}."""
    try:
        tracked, untracked = gitside.status(top)
        head = gitside.slurp(os.path.join(gitside.locate(top)["gitdir"], "HEAD")) or ""
        commit = gitside.text(top, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1))
        return {"commit": commit or None, "branch": head[16:].strip() if head.startswith("ref: refs/heads/") else None,
                "changed": len(tracked), "untracked": len(untracked)}
    except Refused as e:
        return {"error": str(e)}


# ------------------------------------------------------------- the connection

ALIVE = 10     # seconds


def serve(inp, out):
    """One connection from the source: a frame in, one out where it asks for an answer. Ends when the source does."""
    landing = lock = None
    turn, over = threading.Lock(), threading.Event()

    def say(head):
        with turn:
            write_frame(out, head)
            out.flush()

    def alive():
        """A file of gigabytes is hashed here without a word: the source is not to take that for a dead link. And a link
        that carries these words and nothing the other way is one, which only both ends know together: `waited`."""
        with contextlib.suppress(OSError, ValueError):
            while not over.wait(ALIVE):
                say({"alive": 1, "waited": inp.raw.waited() if isinstance(getattr(inp, "raw", None), Heeded) else 0})

    threading.Thread(target=alive, daemon=True).start()
    try:
        while True:
            got = read_frame(inp)
            if got is None:
                return 0
            head, payload = got
            what = head["do"]
            try:
                if what == "hello":
                    answer = {"v": V, "home": os.path.expanduser("~"),
                              "same_home": os.path.realpath(mapped(head["home"])) == os.path.realpath(os.path.expanduser("~"))}
                elif what in ("look", "ids"):
                    answer = look(head) if what == "look" else ids(head)
                elif what == "start":
                    if head.get("calm"):   # this process is this connection's alone: the sessions here go first
                        os.nice(5)
                    lock = lock or Lock(os.path.join(cargo_dir(head["op"]), "lock"), end_holder=True)
                    landing = Landing(head["op"], head["session"], create=True)
                    answer = {}
                elif what in ("put", "data", "pack"):
                    answer = getattr(landing, what)(head, zlib.decompress(payload) if head.get("z") else payload)
                elif what == "units":
                    answer = landing.units(head["units"])
                elif what in ("begin", "offer", "ask", "equal", "open", "keep", "close", "tree", "sweep", "tips", "warm", "seal"):
                    answer = getattr(landing, what)(head)
                else:
                    raise FarError("this end knows no %r" % (what,))
            except (LinkLost, MemoryError):
                raise
            except Exception as e:   # said to the source, which decides; the connection is over
                if landing:
                    with contextlib.suppress(OSError):
                        landing.flush()
                full = isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT)
                say({"n": head.get("n"), "error": "the disk is full there" if full else
                                  str(e) if isinstance(e, (FarError, Refused)) else "%s: %s" % (type(e).__name__, e),
                                  "kind": "full" if full else "refused" if isinstance(e, Refused) else "failed"})
                return 1
            if answer is not None:
                if landing:
                    landing.flush()
                say(dict(answer, n=head.get("n")))
    except (LinkLost, BrokenPipeError, ConnectionError):
        return 1
    finally:
        over.set()
        if landing:
            with contextlib.suppress(OSError, ValueError):
                landing.end()
        if lock:
            lock.close()


def main():
    out = os.fdopen(os.dup(1), "wb", buffering=1 << 16)
    os.dup2(2, 1)   # nothing else may write into the connection
    return serve(io.BufferedReader(Heeded(sys.stdin.buffer.raw), 1 << 18), out)
