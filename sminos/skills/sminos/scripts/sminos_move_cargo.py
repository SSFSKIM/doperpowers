#!/usr/bin/env python3
"""sminos_move_cargo — what a session is made of, brought to another machine
(docs/doperpowers/specs/2026-12-26-session-move-design.md, D4, D5, D8 and contract X4). Runs on Python 3.9, imports
nothing of sminos.py.

What the mover calls. `op` is the move's id, `link` has `argv(command)`: the argv that runs a shell command on the
other machine. Each returns JSON-able dicts, can be made again after a crash at any point, and raises `Refused` with
one sentence where it cannot be done, `LinkLost` where the connection ended, `Cancelled` where `cancelled()` said so.

At the source:

    plan(session, link)              what would come, how large, what refuses it; writes nothing at either end
    copy(session, op, link)          one pass while the session works; bytes already there do not go again
    fence(session, op)               conversation and job record set aside, once the process is gone (D8)
    unfence(session, op)
    final(session, op, link, leave)  the last pass, read behind the fence; the far end then holds everything, proved.
                                     `leave`: files that stay there as they are
    changed_since(op, folders)       files under `folders` written after the last pass read them

At the destination:

    place(op)  verify(op)  fresh(op)  take_back(op)

At either, after the commit: `settle(op, remote)`; when the move is over for good: `clean(op)`.

How a pass goes. `sminos_move_find` lists the units afresh; each is walked, and a file whose stat is what the last
pass saw is passed over. Changed ones are read once: that reading is what is hashed, sent and recorded, so the far end
is held against what was read and not against what the source has become since. First the commits, then the files: the
far end takes from its own disk whatever it has (its clone's object store, what an earlier move left there) and asks
for the rest.

Four threads: the caller's reads and hashes, a pool compresses, one writes, one reads the answers and never waits for
the writer. What is read ahead of the connection is bounded by WINDOW.
"""

import contextlib
import mmap
import os
import queue
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor

import sminos_move_find as finding
import sminos_move_git as gitside
import sminos_move_landing as landing
from sminos_move_landing import fresh, place, take_back, verify  # noqa: F401  (the destination's part of X4)
from sminos_move_wire import (ABSENT, ANCHOR, BLOCK, V, Cancelled, FarError, LinkLost, Lock, Refused, at, blob_id, block_id, cargo_dir,
                              clone, digest, entry_of, file_id, folds, grid_from, grid_id, lexists, look_at, mapped, read_frame, read_json, real,
                              remove, squeeze, state_root, system, tells, temp, unchanged, walk, whole_copies, write_frame, write_json)

FAR = '"${SMINOS_HOME:-${DAEMON_HOME:-$HOME/.claude/sminos}}"/moves/far cargo'
WINDOW = 64 << 20       # bytes read and not yet gone
BATCH, BATCH_BYTES = 400, 4 << 20
STALL = 120             # seconds without a word from the far end, which says it is alive every ten
OPENING = 60            # more for its first word: a new connection to a slow machine
STUCK = 60              # and with its words, while it waits for ours and what is written here does not go: seen once, half
                        # way through 2 GB, both ssh processes well and nothing under way between them
OLD, AGED = 14 * 86400, 3 * 86400   # a transcript older than OLD arrives as AGED: gzip jobs take the old, the engine restarts the young
LARGE = 200 << 20       # a folder worth naming in the check
JUST_NOW = 60           # seconds: a file written to since is one that something may be writing to
LOCK_WAIT, LOCK_STALE = 15, 600
ROUNDS = 5              # tries to read a file, or a worktree's git state, that is written meanwhile
NOW = 50 * 10 ** 6      # a file changed so many ns before it was read may change again within the same time stamp


# ------------------------------------------------------------ the connection

class Far:
    def __init__(self, argv, cancelled=None, progress=None, rate=None):
        self.err = tempfile.TemporaryFile()
        try:
            self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err, bufsize=1 << 18)
        except OSError as e:
            raise LinkLost("the other machine could not be asked: %s" % e)
        self.cancelled, self.progress = cancelled or (lambda: False), progress
        self.cond = threading.Condition()
        self.out, self.waiting, self.n, self.held = queue.SimpleQueue(), {}, 0, 0
        self.exc, self.sent, self.heard, self.closing, self.busy = None, 0, time.monotonic() + OPENING, False, 0
        self.stuck = False
        self.read, self.writing, self.waited = 0, None, 0   # read here for it; since when a write has not returned; how long it has waited
        self.pool, self.rate = ThreadPoolExecutor(3), rate
        self.threads = [threading.Thread(target=t, daemon=True) for t in (self.writer, self.reader)]
        for t in self.threads:
            t.start()

    def fail(self, exc):
        with self.cond:
            self.exc = self.exc or exc
            self.cond.notify_all()

    def lost(self):
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.p.wait(2)
        self.err.seek(0)
        said = self.err.read()[-2000:].decode("utf-8", "replace").strip().splitlines()
        return LinkLost("the connection to the other machine ended%s" % (": " + said[-1] if said else ""))

    def writer(self):
        try:
            while True:
                if self.out.empty():
                    self.writing = time.monotonic()
                    self.p.stdin.flush()
                self.writing = None
                item = self.out.get()
                if item is None:
                    self.p.stdin.close()
                    return
                head, payload, holds = item
                if isinstance(payload, Future):
                    z, payload = payload.result()
                    if z:
                        head = dict(head, z=1)
                if self.rate and payload:
                    self.p.stdin.flush()
                    time.sleep(len(payload) / self.rate)
                self.writing = time.monotonic()
                write_frame(self.p.stdin, head, payload)
                self.writing = None
                with self.cond:
                    self.sent += len(payload) + 100
                    self.held -= holds
                    self.busy -= 1
                    self.cond.notify_all()
        except (OSError, ValueError):
            self.fail(self.lost())

    def reader(self):
        try:
            while True:
                got = read_frame(self.p.stdout)
                if got is None:
                    if not self.closing:
                        self.fail(self.lost())
                    return
                head = got[0]
                self.heard = time.monotonic()
                if "alive" in head:
                    self.waited = head.get("waited") or 0
                    continue
                if head.get("error"):
                    kind = head.get("kind")
                    self.fail(Refused(head["error"]) if kind in ("refused", "full") else FarError(head["error"]))
                    return
                with self.cond:
                    then = self.waiting[head["n"]]
                then(head)
                with self.cond:   # only now: whoever waits for the answer waits for what it does
                    del self.waiting[head["n"]]
                    self.cond.notify_all()
        except (OSError, ValueError, LinkLost):
            self.fail(self.lost())
        except Exception as e:   # a bug of ours must not leave the caller waiting
            self.fail(e)

    def wait(self, done):
        with self.cond:
            while not done():
                self.check()
                self.cond.wait(0.25)
                if self.progress:
                    self.progress(self)
                if time.monotonic() - self.heard > STALL and (self.waiting or self.held):
                    self.exc, self.stuck = LinkLost("the other machine has not answered for %d s" % STALL), True
                writing = self.writing
                if self.waited > STUCK and writing and time.monotonic() - writing > STUCK:
                    self.stuck = self.exc is None
                    self.exc = self.exc or LinkLost("the connection has carried nothing to the other machine for %d s" % STUCK)
            self.check()

    def check(self):
        if self.exc:
            raise self.exc
        if self.cancelled():
            raise Cancelled("the copy was stopped")

    def reserve(self, n):
        if self.held and self.held + n > WINDOW:
            self.wait(lambda: not self.held or self.held + n <= WINDOW)
        self.check()
        with self.cond:
            self.held += n

    def release(self, n):
        with self.cond:
            self.held -= n
            self.cond.notify_all()

    def post(self, head, payload=b"", then=None, holds=0):
        """Queued to be sent. `then(answer)` runs on the reading thread and may post, never wait."""
        with self.cond:
            if then:
                self.n += 1
                head = dict(head, n=self.n)
                self.waiting[self.n] = then
            self.busy += 1
        self.read += len(payload)
        if len(payload) > 256:
            payload = self.pool.submit(squeeze, payload)
        self.out.put((head, payload, holds))

    def call(self, head, payload=b""):
        got = []
        self.post(head, payload, got.append)
        self.wait(lambda: got)
        return got[0]

    def drain(self):
        self.wait(lambda: not self.waiting and not self.busy)

    def close(self):
        self.closing = True
        if self.exc is None:
            self.out.put(None)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.p.wait(10)
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        self.out.put(None)
        for t in self.threads:
            t.join(5)
        self.pool.shutdown(wait=True)
        for f in (self.p.stdin, self.p.stdout, self.err):
            with contextlib.suppress(OSError, ValueError):
                f.close()


@contextlib.contextmanager
def far_end(link, cancelled=None, progress=None, rate=None):
    far = Far(link.argv(FAR), cancelled, progress, rate)
    try:
        said = far.call({"do": "hello", "v": V, "home": os.path.expanduser("~")})
        if said["v"] != V:
            raise Refused("the other machine's sminos copies sessions in another way (%s there, %s here): bring both to one version" % (said["v"], V))
        if not said["same_home"]:   # D4: everything keeps its path, and transcripts name absolute ones
            raise Refused("the home folder there is %s and here %s, and a session keeps its paths" % (said["home"], os.path.expanduser("~")))
        yield far
    except LinkLost:
        if far.stuck:
            link.afresh()   # what carries nothing for this one would carry nothing for the next
        raise
    finally:
        far.close()


# ---------------------------------------------------------------- the source

class Source:
    """One session's cargo as this machine reads it, and what of it the far end is known to hold."""

    def __init__(self, session, op=None, config=None, options=None):
        self.session, self.op = session, op
        self.dir = cargo_dir(op) if op else None
        kept = read_json(os.path.join(self.dir, "source.json")) if op else None
        if kept and kept["session"] != session:
            raise Refused("the move %s is of another session" % op)
        self.kept = kept or {"session": session, "op": op, "options": options or {}, "config": config, "began": time.time(),
                             "scan": None, "units": {}, "gen": None, "whole": False, "next": 0, "looked": [], "final": None}
        if options is not None:
            self.kept["options"] = options
        self.scan = finding.Scan(self.kept["scan"])
        self.have, self.dirty, self.found = {}, set(), None

    def finder(self):
        return finding.Finder(self.session, self.op, self.kept["config"], self.kept["options"], self.scan)

    def entries(self, key):
        """{rel: entry} of the unit as the far end holds it, from the passes before."""
        if key not in self.have:
            n = self.kept["units"].get(key, {}).get("n")
            self.have[key] = (read_json(os.path.join(self.dir, "have", "%d.json" % n), {}) if n is not None else None) or {}
        return self.have[key]

    def save(self):
        self.kept["scan"] = self.scan.kept()
        for key in self.dirty:
            if key in self.kept["units"]:
                write_json(os.path.join(self.dir, "have", "%d.json" % self.kept["units"][key]["n"]), self.have[key])
        self.dirty.clear()
        write_json(os.path.join(self.dir, "source.json"), self.kept)

    def take_units(self, units):
        """The units of this pass under the numbers their files here have."""
        now = {}
        for u in units:
            old = self.kept["units"].get(u["key"])
            if old:
                n = old["n"]
            else:
                n = self.kept["next"]
                self.kept["next"] += 1
            now[u["key"]] = dict(u, n=n)
        for key, u in self.kept["units"].items():
            if key not in now:
                self.have.pop(key, None)
                remove(os.path.join(self.dir, "have", "%d.json" % u["n"]))
        self.kept["units"] = now

    def cached(self, unit, rel, found):
        """What the file at `rel` holds, where that is known without reading it: from this move's last pass, or from
        the move that brought it here."""
        e = self.entries(unit["key"]).get(rel)
        if e and tells(found, e):
            return e
        k = self.known(unit).get(rel)
        if k and k[0] == "f" and tells(found, k):
            st = found[1]
            return entry_of(st, k[4], k[5])
        return None

    def known(self, unit):
        if not hasattr(self, "_known"):
            self._known = {}
        if unit["key"] not in self._known:
            self._known[unit["key"]] = (landing.known_of(unit) or {}).get("entries") or {}
        return self._known[unit["key"]]


def src_of(unit):
    return unit.get("src") or unit["path"]


def wanted_time(unit, mtime, began):
    """D4: a transcript so old that a nightly job would compress it arrives younger, yet not young enough to look at work."""
    if unit.get("clamp") and mtime < (began - OLD) * 10 ** 9:
        return int(began - AGED) * 10 ** 9
    return mtime


def read_small(path):
    """(stat, bytes, whether nothing changed it meanwhile) of a file read whole, or None where it is gone."""
    for turn in range(ROUNDS):
        try:
            with open(path, "rb") as f:
                st = os.fstat(f.fileno())
                data = f.read(BLOCK + 1)
                end = os.fstat(f.fileno())
        except FileNotFoundError:
            return None
        if len(data) == min(st.st_size, BLOCK + 1) and end.st_ctime_ns == st.st_ctime_ns:
            return st, data, True
        time.sleep(0.02 * turn)
    return st, data, False


def branches_of(w):
    """(the branches its git folder is on or returns to, those with the ones a move carried, others it was on)."""
    own, side = gitside.branches_of(w["gitdir"])
    known, elsewhere = landing.known_git(w["path"], w["session"]).get("branches") or {}, gitside.occupied(w["repo"], w["gitdir"])
    return own, list(dict.fromkeys(own + [b for b in known if b not in elsewhere])), [b for b in side if b not in elsewhere]


def git_state(w):
    """What git holds of a worktree beside its files. `wants` is every object it needs that a clone may lack."""
    common, gitdir, top = w["repo"], w["gitdir"], w["path"]
    reserved, own, side = branches_of(w)
    now = gitside.refs(common, *own, *side)
    named = gitside.existing(common, gitside.named_objects(gitdir) | set(now.values()))
    upstream = {b: gitside.upstream(common, b) for b in now if b in own}
    behind = [said["remote"] for said in upstream.values() if said.get("remote", ".") != "."]
    remote = gitside.refs(common, *["refs/remotes/%s/%s" % (r, said["merge"][11:]) for said in upstream.values()
                                    for r in [said.get("remote")] if r in behind and said.get("merge", "").startswith("refs/heads/")])
    return {"key": top, "path": top, "repo": common, "repo_there": common, "gitdir": gitdir,
            "head": (gitside.slurp(os.path.join(gitdir, "HEAD")) or "").strip(), "reserved": reserved,
            "branches": {b: o for b, o in now.items() if b in own}, "side": {b: o for b, o in now.items() if b not in own},
            "upstream": upstream, "remote_refs": remote,
            "wants": sorted(set(named) | gitside.staged_blobs(top) | set(remote.values())),
            "own_settings": lexists(os.path.join(gitdir, "config.worktree")),
            "index": gitside.index_digest(top)}


class Pass:
    def __init__(self, source, far, last=False, progress=None):
        self.s, self.far, self.last = source, far, last
        self.began = time.monotonic()
        self.read = self.files = 0
        self.touched, self.torn, self.again, self.notes = [], [], [], []
        self.tips, self.delivered = {}, source.kept.setdefault("delivered", {})
        self.lock, self.opened, self.stale = threading.Lock(), False, set()

    # commits

    def commits(self, w):
        """The objects of a worktree that the other clone lacks, sent as one pack."""
        common = w["repo"]
        done = self.delivered.setdefault(common, [])
        wants = set(w["wants"]) - set(done)
        if not wants:
            return
        if common not in self.tips:
            said = self.far.call({"do": "tips", "repo": common, "ours": sorted(gitside.named(common))})["tips"]
            self.tips[common] = sorted(gitside.existing(common, said))
        haves = set(self.tips[common]) | set(gitside.existing(common, done))
        edge = gitside.severed(common, wants, haves)
        if edge:
            raise Refused("the clone %s is shallow, and the history behind %s is in neither" % (gitside.checkout_of(common), edge[0][:9]))
        p = gitside.pack(common, wants, haves)
        try:
            data = p.stdout.read(BLOCK)
            any_ = int.from_bytes(data[8:12], "big") > 0
            if any_:
                while data:
                    self.far.reserve(len(data))
                    self.far.post({"do": "pack", "repo": common}, data, holds=len(data))
                    data = p.stdout.read(BLOCK)
            said = p.stderr.read()
            if p.wait():
                raise Refused("git could not pack the commits of %s: %s" % (w["path"], said.decode("utf-8", "replace").strip()[-200:]))
            if any_:
                self.far.call({"do": "pack", "repo": common, "end": 1})
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
            p.stderr.close()
        done += sorted(wants)

    # files

    def unit(self, u, full):
        """Everything of one unit that changed since the far end took it: returns what `big` is to send after."""
        key, root, far = u["key"], src_of(u), self.far
        have, unread = self.s.entries(key), []
        found = walk(u, root, unread)
        for rel in unread:
            self.unreadable(at(root, rel))
        far.post({"do": "begin", "key": key, "full": full}, then=lambda _: None)
        dirs, links, small, big = [], [], [], []
        for rel, what in found.items():
            if what[0] != "f":
                if full or not (rel in have and tells(what, have[rel])):
                    (dirs if what[0] == "d" else links).append([rel, what[1]])
                continue
            if not full and rel in have and tells(what, have[rel]):
                continue
            (small if what[1].st_size <= BLOCK else big).append(rel)
        gone = [rel for rel in have if rel not in found]
        for i in range(0, max(len(dirs), len(links), len(gone), 1), 5000):
            part = {"dirs": sorted(dirs)[i:i + 5000], "links": sorted(links)[i:i + 5000], "gone": gone[i:i + 5000]}
            if any(part.values()):
                far.post(dict({"do": "tree", "key": key}, **part), then=self.tree_taken(key, part))
        self.small(u, root, found, small)
        ask = []
        for i in range(0, len(big), 100):
            some, got = big[i:i + 100], []
            far.post({"do": "ask", "key": key, "files": [[r, found[r][1].st_size, self.staged_name(u, r)] for r in some]},
                     then=lambda head, got=got: got.extend(head["has"]) or got.append(None))
            ask.append((some, got))
        return found, ask

    def tree_taken(self, key, part):
        def then(_):
            with self.lock:
                have = self.s.entries(key)
                have.update({rel: ["d", mode] for rel, mode in part["dirs"]})
                have.update({rel: ["l", target] for rel, target in part["links"]})
                for rel in part["gone"]:
                    have.pop(rel, None)
                self.s.dirty.add(key)
        return then

    def staged_name(self, u, rel):
        """For a large file of a worktree, the blob the index says it is: the other clone may have it."""
        if u["kind"] != "worktree":
            return None
        said = gitside.git(u["top"], "ls-files", "-s", "-z", "--", ":(literal)" + rel)
        return said.split(b" ")[1].decode() if said else None

    def taken(self, u, rel, entry):
        with self.lock:
            self.s.entries(u["key"])[rel] = entry
            self.s.dirty.add(u["key"])

    def small(self, u, root, found, rels, read=False, copy=None):
        """`copy`: where the one file is read, when that is a copy of it."""
        batch, size = [], 0
        for rel in sorted(rels):
            e = None if read else self.s.cached(u, rel, found[rel])
            if e:
                item = [rel, e, None]
            else:
                got = self.small_file(u, rel, copy or at(root, rel))
                if got is None:
                    continue
                item = [rel] + got
                self.read += len(got[1])
                self.files += 1
                self.touched.append((at(root, rel), got[0]))
            batch.append(item)
            size += len(item[2] or b"")
            if len(batch) >= BATCH or size >= BATCH_BYTES:
                self.offer(u, batch, size)
                batch, size = [], 0
        if batch:
            self.offer(u, batch, size)

    def small_file(self, u, rel, path):
        started = time.time_ns()
        try:
            got = read_small(path)
        except PermissionError:
            self.unreadable(path)
            got = None
        if got is None:
            self.gone(u, [rel])
            return None
        st, data, whole = got
        if max(st.st_size, len(data)) > BLOCK or self.last and not whole:   # large by now, or to be read again
            self.again.append((u, rel))
            return None
        e = entry_of(st, blob_id(data), None)
        e[2] = len(data)
        if not whole or started - st.st_mtime_ns < NOW:
            e[7] = 0
        return [e, data]

    def unreadable(self, path):
        """The check refuses these. One that became so since does not go missing quietly at the last."""
        if self.last:
            raise Refused("%s may not be read, so the copy would lack it" % path)
        self.notes.append([path, "may not be read"])

    def gone(self, u, rels):
        """Files that went away, or may not be read, since they were listed: whatever was sent of them is dropped at both
        ends, so that no older version, and no half of one, passes for the file."""
        part = {"dirs": [], "links": [], "gone": rels}
        self.far.post(dict({"do": "tree", "key": u["key"]}, **part), then=self.tree_taken(u["key"], part))

    def offer(self, u, batch, size):
        self.far.reserve(size)
        row = lambda rel, e: [rel, e[1], e[2], wanted_time(u, e[3], self.s.kept["began"]), e[4]]
        rows = [row(rel, e) for rel, e, _ in batch]

        def then(head):
            want = set(head["want"])
            send = [i for i in sorted(want) if batch[i][2] is not None]
            for i, (rel, e, data) in enumerate(batch):
                if i not in want:
                    self.taken(u, rel, e)
                elif data is None:
                    self.again.append((u, rel))
            n = sum(len(batch[i][2]) for i in send)
            self.far.release(size - n)
            if send:
                self.far.post({"do": "put", "key": u["key"], "files": [rows[i] for i in send]},
                              b"".join(batch[i][2] for i in send),
                              then=lambda _: [self.taken(u, batch[i][0], batch[i][1]) for i in send], holds=n)
        self.far.post({"do": "offer", "key": u["key"], "files": rows}, then=then)

    def big(self, u, root, found, asked):
        for rels, got in asked:
            self.far.wait(lambda: got)
            for rel, has in zip(rels, got):
                self.big_file(u, rel, at(root, rel), found[rel], has)

    def big_file(self, u, rel, path, found, has):
        far, key = self.far, u["key"]
        head = {"key": key, "rel": rel}
        started, self.opened = time.time_ns(), False
        try:
            f = open(path, "rb")
        except FileNotFoundError:
            return self.gone(u, [rel])
        except PermissionError:
            self.unreadable(path)
            return self.gone(u, [rel])
        with f:
            st = os.fstat(f.fileno())
            size = st.st_size
            times = {"mode": stat.S_IMODE(st.st_mode), "mtime": wanted_time(u, st.st_mtime_ns, self.s.kept["began"])}

            def answered(entry, torn):
                def then(answer):
                    if not answer.get("torn"):
                        self.taken(u, rel, entry)
                    if torn or answer.get("torn"):
                        self.torn.append((u, rel))
                return then
            e = self.s.cached(u, rel, ("f", st))
            if e and has and has[0] == size and has[1] == e[5]:
                far.post(dict(head, do="equal", **times), then=answered(e, False))
                return
            if size <= BLOCK:   # cut short since it was listed
                self.again.append((u, rel))
                return
            old_size, old_grid, anchors = has or (0, [], [])
            shift = any(os.pread(f.fileno(), ANCHOR, i * BLOCK).hex() != a for i, a in enumerate(anchors)
                        if i * BLOCK + ANCHOR <= min(size, old_size))
            if shift:
                grid = self.rebuilt(path, size, head, old_size, old_grid, anchors)
            else:
                grid = self.grown(f, size, head, old_size, old_grid)
            if grid is None:   # it became shorter while it was read
                self.again.append((u, rel))
                return
            end = os.fstat(f.fileno())
            entry = entry_of(st, grid_id(grid, size), grid)
            if started - st.st_mtime_ns < NOW:
                entry[7] = 0
            self.read += size
            self.files += 1
            self.touched.append((path, entry))
            # Written to while it was read: the same bytes a second time, as where it only grew, were all there at one
            # moment between the two readings. Else it is to be read again.
            torn = False
            if end.st_ctime_ns != st.st_ctime_ns:
                f.seek(0)
                torn = grid_from(f, size)[0] != grid
        then = answered(entry, torn)
        if size == old_size and grid == old_grid:
            far.post(dict(head, do="equal", **times), then=then)
        else:
            if not self.opened:
                far.post(dict(head, do="open", rebuild=False))
            far.post(dict(head, do="close", size=size, grid=grid, **times), then=then)

    def bytes_at(self, head, pos, data):
        if not self.opened:
            self.opened = True
            self.far.post(dict(head, do="open", rebuild=False))
        self.far.reserve(len(data))
        self.far.post({"do": "data", "at": pos}, data, holds=len(data))

    def grown(self, f, size, head, old_size, old_grid):
        """A file that stands on its old grid: the blocks that differ, and of the old last one what was added to it."""
        grid, pos = [], 0
        while pos < size:
            data = f.read(min(BLOCK, size - pos))
            if len(data) < min(BLOCK, size - pos):
                return None
            i, ident = len(grid), block_id(data)
            grid.append(ident)
            old = min(BLOCK, old_size - pos) if i < len(old_grid) else 0
            if old and old == len(data) and ident == old_grid[i]:
                pass
            elif old and old < len(data) and block_id(data[:old]) == old_grid[i]:
                self.bytes_at(head, pos + old, data[old:])
            else:
                self.bytes_at(head, pos, data)
            pos += len(data)
        return grid

    def rebuilt(self, path, size, head, old_size, old_grid, anchors):
        """A file something was cut out of, or put into: old blocks are found again by how they begin. Looked for in a
        copy: a mapped file that is cut short meanwhile ends the process that reads it."""
        copy = self.copy_to("pieces")
        try:
            clone(path, copy)
            if os.path.getsize(copy) != size:
                return None
            with open(copy, "rb") as f:
                return self.pieced(f, size, head, old_size, old_grid, anchors)
        except FileNotFoundError:
            return None
        finally:
            remove(copy)

    def copy_to(self, name):
        path = os.path.join(self.s.dir, name)
        remove(path)
        return path

    def pieced(self, f, size, head, old_size, old_grid, anchors):
        far = self.far
        far.post(dict(head, do="open", rebuild=True))
        self.opened = True
        with mmap.mmap(f.fileno(), size, access=mmap.ACCESS_READ) as m:
            pos, missed, shift = 0, 0, 0

            def literal(upto):
                for a in range(pos, upto, BLOCK):
                    data = m[a:min(a + BLOCK, upto)]
                    far.reserve(len(data))
                    far.post({"do": "data", "at": a}, data, holds=len(data))

            for j, anchor in enumerate(anchors):
                if missed > 24:
                    break
                first, n = bytes.fromhex(anchor), min(BLOCK, old_size - j * BLOCK)
                spot = j * BLOCK + shift
                if spot < pos or m[spot:spot + len(first)] != first:
                    spot = m.find(first, pos)
                if spot < 0 or spot + n > size or block_id(m[spot:spot + n]) != old_grid[j]:
                    missed += 1
                    continue
                literal(spot)
                far.post({"do": "keep", "from": j * BLOCK, "at": spot, "n": n})
                pos, shift, missed = spot + n, spot - j * BLOCK, 0
            literal(size)
            return [block_id(m[a:min(a + BLOCK, size)]) for a in range(0, size, BLOCK)]

    # the whole

    def run(self, found):
        far, s = self.far, self.s
        for u in found["units"]:
            if u["shape"] == "tree":
                with contextlib.suppress(OSError):
                    u["mode"] = stat.S_IMODE(os.stat(src_of(u)).st_mode)
        s.take_units(found["units"])
        gen = far.call({"do": "units", "units": list(s.kept["units"].values())})["gen"]
        if gen != s.kept["gen"]:   # the far end is not the one these records are of
            s.kept.update(gen=gen, whole=False, delivered={})
            self.delivered = s.kept["delivered"]
        # A pass that was cut short may have told the far end more than is written down here: the next names everything.
        full, s.kept["whole"] = not s.kept.get("whole"), False
        s.save()
        trees = found["worktrees"]
        if self.last:
            for w in trees:
                self.settled_git(w)
        states = dict(zip([w["path"] for w in trees], landing.many(git_state, trees)))
        for w in trees:
            self.commits(states[w["path"]])
        units = list(s.kept["units"].values())
        self.files_of(units, full)
        if self.last:
            still = landing.many(lambda w: self.still(w, states[w["path"]]), trees)
            for w, status in zip(trees, still):
                states[w["path"]] = dict(states[w["path"]], status=status[0]) if status else self.held_still(w)
        elif trees:
            far.call({"do": "warm", "worktrees": list(states.values())})
        s.kept["whole"] = True
        return states

    def files_of(self, units, full=False):
        far, later = self.far, []
        for u in units:
            later.append((u, *self.unit(u, full)))
        for u, found, asked in later:
            self.big(u, src_of(u), found, asked)
        far.drain()
        for _ in range(ROUNDS):
            more, self.again, torn, self.torn = self.again, [], self.torn, []
            if not more and not (torn and self.last):
                self.torn = torn
                break
            if torn:
                time.sleep(0.1)
            for key in {u["key"] for u, _ in more + torn}:
                u = self.s.kept["units"][key]
                rels = sorted({r for x, r in more + torn if x["key"] == key})
                found = {r: w for r, w in walk(dict(u, shape="files", only=rels), src_of(u)).items() if w[0] == "f"}
                if set(rels) - set(found):
                    self.gone(u, sorted(set(rels) - set(found)))
                self.small(u, src_of(u), found, [r for r in found if found[r][1].st_size <= BLOCK], read=True)
                for rel in [r for r in found if found[r][1].st_size > BLOCK]:
                    has = far.call({"do": "ask", "key": key, "files": [[rel, found[rel][1].st_size, None]]})["has"][0]
                    self.big_file(u, rel, at(src_of(u), rel), found[rel], has)
            far.drain()
        if self.last:
            rest, self.again, self.torn = self.again + self.torn, [], []
            for key, rel in sorted({(u["key"], rel) for u, rel in rest}):
                self.at_once(self.s.kept["units"][key], rel)
        if full:
            for u in units:
                far.post({"do": "sweep", "key": u["key"]}, then=lambda _: None)
            far.drain()

    def at_once(self, u, rel):
        """The last pass takes no half of two versions: a file that never holds still is sent as it was at one moment."""
        path, copy = at(src_of(u), rel), self.copy_to("whole")
        try:
            st = os.lstat(path)
            clone(path, copy, whole=True)
            os.utime(copy, ns=(st.st_mtime_ns, st.st_mtime_ns))
            os.chmod(copy, stat.S_IMODE(st.st_mode) | 0o400)   # Linux clones the bytes alone
            st = os.lstat(copy)
            if st.st_size <= BLOCK:
                self.small(u, src_of(u), {rel: ("f", st)}, [rel], read=True, copy=copy)
            else:
                has = self.far.call({"do": "ask", "key": u["key"], "files": [[rel, st.st_size, None]]})["has"][0]
                self.big_file(u, rel, copy, ("f", st), has)
            self.far.drain()
        except FileNotFoundError:
            self.gone(u, [rel])
            return self.far.drain()
        except OSError:
            self.again.append((u, rel))
        finally:
            remove(copy)
        if self.again or self.torn:
            raise Refused("%s changes faster than it can be read" % path)
        self.notes.append([path, "was being written all the time: it comes as it was at one moment of the last pass"])

    def settled_git(self, w):
        """No git command holds this worktree's state. A lock nobody has touched for long is a dead one's: it stays."""
        until = time.monotonic() + LOCK_WAIT
        while True:
            lock = gitside.held_lock(w["gitdir"])
            if lock is None:
                return
            with contextlib.suppress(OSError):
                if time.time() - os.stat(lock).st_mtime > LOCK_STALE:
                    if lock not in self.stale:
                        self.notes.append([lock, "is a lock some git command left behind, and does not come"])
                    self.stale.add(lock)
                    return
            if time.monotonic() > until:
                raise Refused("a git command has been at work in %s for %d s" % (w["path"], LOCK_WAIT))
            self.far.check()
            time.sleep(0.1)

    def still(self, w, state):
        """(git status,) where the worktree's git state was read at one moment: its folder as it was sent is what git
        says it is now. None where a command left running here changed it meanwhile."""
        unit = self.s.kept["units"]["git:" + w["path"]]
        if (git_state(w) == state and self.as_sent(unit)
                and gitside.held_lock(w["gitdir"]) in self.stale | {None}):
            return (self.status_of(w),)
        return None

    def as_sent(self, unit):
        root, have = src_of(unit), self.s.entries(unit["key"])
        found = walk(unit, root)
        return set(found) == set(have) and all(unchanged(at(root, rel), what, have[rel]) for rel, what in found.items())

    def held_still(self, w):
        for turn in range(ROUNDS):
            time.sleep(0.2 * turn)
            self.settled_git(w)
            state = git_state(w)
            self.commits(state)
            self.files_of([self.s.kept["units"]["git:" + w["path"]]])
            status = self.still(w, state)
            if status:
                return dict(state, status=status[0])
        raise Refused("git state in %s changes faster than it can be read" % w["path"])

    def status_of(self, w):
        """`git status` here, where the files still are what was sent; None where a command goes on writing: then the
        files' own hashes are the evidence."""
        said = gitside.status(w["path"])
        if self.as_sent(self.s.kept["units"]["wt:" + w["path"]]):
            return said
        self.notes.append([w["path"], "is still being written to by a command here"])
        return None

    def meanwhile(self):
        """Bytes that came to the files of this pass since they were read: what the next one has at least."""
        n = 0
        for path, e in self.touched:
            with contextlib.suppress(OSError):
                st = os.stat(path)
                if st.st_mtime_ns != e[3] or st.st_size != e[2]:
                    n += max(st.st_size - e[2], 1)
        return n


# -------------------------------------------------------------------- X4: source

def counted(progress, started):
    """A caller's progress function, told at most once a second."""
    if progress is None:
        return None
    last = [0.0]

    def tell(far):
        now = time.monotonic()
        if now - last[0] >= 1:
            last[0] = now
            progress({"sent": far.sent, "read": far.read, "seconds": round(now - started, 1)})
    return tell


def ask_look(source, far, found, only=None):
    units = [u for u in found["units"] if only is None or u["key"] in only]
    worktrees = [w for w in found["worktrees"] if only is None or "wt:" + w["path"] in only]
    states = []
    for w in worktrees:
        reserved, own, _ = branches_of(w)
        states.append({"key": w["path"], "path": w["path"], "repo": w["repo"], "branches": gitside.refs(w["repo"], *own),
                       "reserved": reserved, "tips": sorted(gitside.named(w["repo"]))})
    said, unsure = far.call({"do": "look", "typed": True, "session": source.session, "units": units, "worktrees": states,
                              "checkouts": found["checkouts"] if only is None else []}), {}   # git reads each whole, for the plan alone
    if "system" not in said:
        raise Refused("the other machine's sminos is older than this one: update it there first")
    for u in units:
        if u["rule"] == "own":   # the same size at both ends: whether it is the same file only its content says
            for rel, (_, _, now) in (said["units"][u["key"]].get("drift") or {}).items():
                local = listed(found, u)[0].get(rel)
                if now and now[0] == "f" and local and local[0] == "f" and local[1].st_size == now[1]:
                    unsure.setdefault(u["key"], (u["path"], []))[1].append(rel)
    said["ids"] = far.call({"do": "ids", "files": unsure})["ids"] if unsure else {}
    return said


def optional(unit):
    return unit["kind"] in ("outside", "tmp") and not unit.get("starts")


def weigh(source, found, said, only=None):
    """What the far end's look means: (refused, dropped units with why). A folder outside the session's own that is in
    the way there stays behind; anything else in the way refuses the move."""
    refused, dropped = [], []

    def refuse(key, path, why, fix=None):
        row = {"key": key, "path": path, "why": why}
        if fix:
            row["fix"] = fix
        refused.append(row)

    for u in found["units"]:
        if only is not None and u["key"] not in only:
            continue
        there, shut = said["units"][u["key"]], unreadable(u, listed(found, u))
        bad = [(p, "is a link here, and the copy would not follow it" if u["shape"] == "tree" and p == src_of(u) and os.path.islink(p)
                else "may not be read") for p in shut] + [(at(u["path"], rel), "cannot be looked at there") for rel in there["closed"]]
        if there["odd"]:
            bad.append((u["path"], "is there, and is no folder of its own"))
        bad += [(at(u["path"], rel), why) for rel, why in unnameable(u, listed(found, u)[0], folds(os.path.dirname(src_of(u))), there["folds"], said["system"]["os"])]
        if not there["writable"] and not there["there"]:
            bad.append((u["path"], "cannot be made there: its folder is not writable"))
        if there["there"]:
            if u["rule"] == "strict" and not there["known"]:
                bad.append((u["path"], "is there already, put there by another session's move: `--without` leaves it to that one"
                            if there["others"] else "is there already, and no move put or left it there"))
            listing = listed(found, u)[0]
            blocked = set()
            for rel, barrier in (there.get("barriers") or {}).items():
                if rel in listing and (why := landing.blocked_by(barrier, listing[rel][0])):
                    blocked.add(rel)
                    bad.append((at(u["path"], rel), why))
            for rel, (what, base, now) in (there.get("drift") or {}).items():
                path = at(u["path"], rel)
                if path in shut or rel in blocked:
                    continue
                if u["rule"] == "strict":
                    bad.append((path, {"new": "was made there since the last move", "gone": "was deleted there since the last move"}
                                .get(what, "changed there since the last move")))
                elif u["rule"] == "own" and now and rel in listing and not ours_yields(
                        source, u, rel, listing[rel], base, now, said["ids"].get(u["key"], {}).get(rel)):
                    bad.append((path, "is there with other content" if base is None else "changed at both ends since the last move"))
        if bad and optional(u):
            dropped.append((u, "%s %s" % bad[0]))
        else:
            for path, why in bad[:20]:
                refuse(u["key"], path, why)
            if len(bad) > 20:
                refuse(u["key"], u["path"], "has %d more like it" % (len(bad) - 20))
    for w in found["worktrees"]:
        there, key = said["worktrees"].get(w["path"]), "wt:" + w["path"]
        if there is None:
            continue
        top = gitside.checkout_of(w["repo"])
        if not there["clone"]:
            url = gitside.setting(w["repo"], "remote.origin.url")
            refuse(key, top, "is not cloned there", "git clone %s %s" % (url or "{host}:" + top, top))
            continue
        for name, why in there["conflicts"]:
            at_there = (there.get("at") or {}).get(name)
            if why.startswith("is checked out") or not at_there or not gitside.is_ancestor(w["repo"], at_there, name):
                refuse(key, name, why)
        if there["registered"]:
            refuse(key, w["path"], "is registered in the clone there and its folder is gone", "git -C %s worktree prune" % top)
        if there["tips"] and not gitside.related(w["repo"], there["tips"]):
            refuse(key, top, "is another repository there: the two have no commit in common")
    # Two --with paths can name a folder and something inside it. A dropped folder may
    # actually be a link there. No other unit, even one checked on a prior pass, goes through it.
    roots = {u["path"] for u, _ in dropped}
    for u in found["units"]:
        if u["path"] not in roots and any(finding.inside(u["path"], p) for p in roots):
            why = "lies inside a folder that stays behind"
            if optional(u):
                dropped.append((u, why))
            else:
                refuse(u["key"], u["path"], why)
    return refused, dropped


def one_name(rel):
    """What a disk that takes names in either case, and letters in either form, goes by."""
    return unicodedata.normalize("NFD", rel).casefold()


def unnameable(u, names, here, there, os_there):
    """[(rel, why)] of a unit's names that would not be the same names at the other end. `here`, `there`: whether the disk
    takes names that differ in case alone for one."""
    out, seen = [], {}
    for rel in sorted(names):
        if os_there == "darwin":
            try:
                rel.encode()
            except UnicodeEncodeError:
                out.append((rel, "has a name that is not UTF-8, which a Mac's disk does not take"))
                continue
        elif len(os.fsencode(rel.rsplit("/", 1)[-1])) > 255:
            out.append((rel, "has a name of more than 255 bytes, which the disk there does not take"))
        if there and not here:
            first = seen.setdefault(one_name(rel), rel)
            if first != rel:
                out.append((rel, "and %s are one name on the disk there: rename one of them" % first.rsplit("/", 1)[-1]))
    if here and not there and u["kind"] == "worktree":
        # Here git finds a file by a name spelled otherwise; there it is gone, and a new one beside it.
        gone = {one_name(rel): rel for rel in os.fsdecode(gitside.git(u["top"], "ls-files", "-z")).split("\0") if rel and rel not in names}
        if gone:
            for rel in sorted(names):
                git = gone.get(one_name(rel))
                if git:
                    how = "with the same letters in another Unicode form" if unicodedata.normalize("NFC", git) == unicodedata.normalize("NFC", rel) else git
                    out.append((rel, "is spelled otherwise in git (%s), and there the two are not one file: give it git's name first" % how))
    return out


# What has something compiled in it for one system and CPU, told by a name in it: {name: (levels up to the folder that is
# meant, how that one ends, what it is)}.
COMPILED = {"pyvenv.cfg": (1, "", "a Python environment"), "conda-meta": (1, "", "a conda environment"),
            "workspace-state.json": (1, "/.build", "a Swift build"), ".rustc_info.json": (1, "", "a Rust build"),
            "CMakeCache.txt": (1, "", "a CMake build"), "Intermediates.noindex": (2, "", "an Xcode build"),
            "MacOS": (2, ".app", "a Mac app")}
NATIVE = re.compile(r"\.node$|(?:^|[-_])(?:darwin|linux|win32)[-_](?:arm64|x64|x86_64)")


def compiled(root, found):
    """[{path, what, bytes}] of the folders at or under a unit's root that hold something compiled, none inside another,
    the largest first."""
    said = {}
    for rel in found:
        name = rel.rsplit("/", 1)[-1]
        if name in COMPILED:
            levels, end, what = COMPILED[name]
            top = at(root, rel).rsplit("/", levels)[0]
            if top.endswith(end) and finding.inside(top, root):
                said.setdefault(top, what)
        elif NATIVE.search(name) and "/node_modules/" in "/" + rel:
            top = at(root, rel)
            said.setdefault(top[:top.index("/node_modules/", len(root)) + 13], "node modules with compiled parts")
    size = {}
    for top in sorted(said):
        if not any(finding.inside(top, other) for other in size):
            size[top] = 0
    for rel, what in found.items() if size else ():
        if what[0] == "f":
            top = next((up for up in (at(root, r) for r in [*landing.ups(rel), ""]) if up in size), None)
            if top:
                size[top] += what[1].st_size
    return [{"path": top, "what": said[top], "bytes": n} for top, n in sorted(size.items(), key=lambda x: (-x[1], x[0]))]


def listed(found, u):
    """What a unit holds and the folders in it that may not be read, walked once a check."""
    seen = found.setdefault("listed", {})
    if u["key"] not in seen:
        unread = []
        seen[u["key"]] = walk(u, src_of(u), unread), unread
    return seen[u["key"]]


def unreadable(u, listing):
    found, unread = listing
    return [at(src_of(u), rel) for rel in unread + [
        rel for rel, what in found.items() if what[0] == "f" and (what[1].st_uid != os.getuid() or not what[1].st_mode & 0o400)
        and not os.access(at(src_of(u), rel), os.R_OK)]]


def ours_yields(source, unit, rel, local, base, now, there):
    """What comes is what the last move left or what stands there now. Compare only names the walk
    found: a link here where a folder stands there is not a way to look up that folder's children."""
    if local[0] == "d":
        return now[0] == "d"
    if landing.spoken(unit, rel):
        base = None
    if isinstance(base, list):   # kind and mode, where the other end knows to give them
        base = landing.id_of(base) if local[0] == base[0] and (local[0] != "f" or stat.S_IMODE(local[1].st_mode) == base[1]) else None
    if local[0] == "l":
        return local[1] == base or now[0] == "l" and local[1] == now[1]
    if now[0] == "f" and len(now) > 2 and stat.S_IMODE(local[1].st_mode) != now[2]:
        there = None
    if there is None and base is None:
        return False
    e = source.cached(unit, rel, local)
    return (e[4] if e else file_id(at(src_of(unit), rel))[0]) in (there, base)


def anew(look, tries=3):
    """What is made while the session works, made again where a worktree that is removed meanwhile was in its way."""
    while True:
        tries -= 1
        try:
            return look()
        except gitside.Gone:
            if not tries:
                raise


def plan(session, link, config=None, options=None):
    return anew(lambda: planned(session, link, config, options))


def planned(session, link, config, options):
    """The check's part of the cargo (D10). `options`: `with` and `without`, lists of folders to bring or leave, those
    inside one that comes included (an item names its `large` ones);
    `folder_limit` and `folders_limit`, bytes a folder outside the session's own may have to come unasked."""
    source, began = Source(session, None, config, options), time.time()
    try:
        finder = source.finder()
    except ValueError as e:
        raise Refused(str(e))
    found = finder.find()
    if not any(u["key"] == "transcript" for u in found["units"]):
        raise Refused("there is no conversation of %s on this machine" % session)
    with far_end(link) as far:
        said = ask_look(source, far, found)
    here, there_ = system(), said["system"]
    refused, dropped = weigh(source, found, said)
    refused += other_temp(here, there_, next(u["path"] for u in found["units"] if u["key"] == "transcript"))
    left = found["left"] + [{"path": u["path"], "kind": u["kind"], "why": why} for u, why in dropped]
    out, items, need, built, notes = {u["key"] for u, _ in dropped}, [], {}, [], list(found["notes"])
    if not os.path.isdir(state_root()) or os.stat(state_root()).st_dev != os.stat(finder.config).st_dev:
        refused.append({"key": "transcript", "path": state_root(), "why": "is on another disk than the session's files, so they could not be set aside there"})
    for u in found["units"]:
        if u["key"] in out:
            continue
        there, size, files, new = said["units"][u["key"]], 0, 0, 0
        known, listing = source.known(u) if there["known"] else {}, listed(found, u)[0]
        heavy = large(u["path"], listing)
        for rel, what in listing.items():
            if what[0] == "f":
                size += what[1].st_size
                files += 1
                if not tells(what, known.get(rel)):
                    new += what[1].st_size
        need[there["device"]] = need.get(there["device"], 0) + new
        row = {"key": u["key"], "kind": u["kind"], "path": u["path"], "bytes": size, "files": files, "new": new}
        if heavy:
            row["large"] = heavy
        if u.get("why"):
            row["why"] = u["why"]
        items.append(row)
        if any(here[k] != there_[k] for k in ("os", "cpu")):
            built += compiled(u["path"], listing)
    if not whole_copies(state_root()):
        busy = [at(u["path"], rel) for u in found["units"] if u["key"] not in out and u["kind"] in ("job", "tmp", "worktree", "outside")
                for rel, what in listed(found, u)[0].items() if what[0] == "f" and what[1].st_mtime > began - JUST_NOW]
        if busy:
            notes.append("%s was written to just now%s: this machine's disk cannot hold a file still, so one that is written to without a "
                         "pause would undo the move" % (busy[0], " (and %d more)" % (len(busy) - 1) if len(busy) > 1 else ""))
    worktrees, needed = [], {}
    wanted = [w for w in found["worktrees"] if said["worktrees"][w["path"]].get("clone")]
    states = dict(zip([w["path"] for w in wanted], landing.many(git_state, wanted)))
    for w in found["worktrees"]:
        there = said["worktrees"][w["path"]]
        row = {"path": w["path"], "branch": w["branch"], "commit": w["head"], "why": w["why"], "clone": gitside.checkout_of(w["repo"])}
        tracked, untracked = gitside.status(w["path"])
        row.update(changed=len(tracked), untracked=len(untracked))
        if w["others"]:
            row["others"] = w["others"]
        if there.get("clone"):
            wants, haves = set(states[w["path"]]["wants"]), gitside.existing(w["repo"], there["tips"])
            needed.setdefault(w["repo"], [there["device"], set(), haves])[1].update(wants)
            row["commits_bytes"] = gitside.lacking(w["repo"], wants, haves) if wants else 0
            edge = gitside.severed(w["repo"], wants, haves) if wants else []
            if edge:
                refused.append({"key": "wt:" + w["path"], "path": row["clone"], "why": "is a shallow clone, and the history behind %s is in neither" % edge[0][:9],
                                "fix": "git -C %s fetch --unshallow" % row["clone"]})
        worktrees.append(row)
    for repo, (device, wants, haves) in needed.items():   # once for all its worktrees
        need[device] = need.get(device, 0) + (gitside.lacking(repo, wants, haves) if wants else 0)
    for device, n in (said.get("held") or {}).items():
        if device in need:   # an earlier try's copy is there still, and this one goes on from it
            need[device] = max(0, need[device] - n)
    for device, n in need.items():
        if n + landing.FREE_KEEP > said["free"][device]:
            refused.append({"key": "disk", "path": "", "why": "needs %.1f GB there and %.1f GB are free, of which %d GB stay free"
                            % (n / 1e9, said["free"][device] / 1e9, landing.FREE_KEEP >> 30)})
    checkouts = [{"path": p, "here": landing.main_state(p), "there": (said.get("checkouts") or {}).get(p)} for p in found["checkouts"]]
    return {"session": session, "items": items, "worktrees": worktrees, "refused": refused, "left": left, "checkouts": checkouts,
            "need": {str(d): n for d, n in need.items()}, "notes": notes, "hosts": found["hosts"],
            "systems": {"here": here, "there": there_}, "compiled": sorted(built, key=lambda c: -c["bytes"]), "bytes": sum(i["bytes"] for i in items), "new": sum(i["new"] for i in items),
            "free": min([said["free"][d] for d in need] or [0]), "fetch": "rsync -a {host}:{path} {folder}"}


def other_temp(here, there, transcript):
    """What refuses where the temporary folder does not go by one name at both ends."""
    out, name = [], mapped(there["temp"])
    if name != here["temp"]:
        lacks = "there" if here["temp"] == temp()[0] else "here"
        out.append({"key": "temp", "path": there["temp_is"] if lacks == "there" else here["temp_is"],
                    "why": "is the temporary folder %s and goes by no other name, where the session's files need it to be /private/tmp too" % lacks,
                    "fix": "sudo mkdir -p /private && sudo ln -s /tmp /private/tmp"})
    if mapped(there["temp_is"]) != here["temp_is"]:
        # The engine files a conversation by the real path of its folder, which is another one there.
        slug, of = os.path.basename(os.path.dirname(transcript)), re.sub("[^a-zA-Z0-9]", "-", here["temp_is"])
        if slug == of or slug.startswith(of + "-"):
            out.append({"key": "transcript", "path": here["temp_is"], "why": "is where the session was started, and that folder has "
                        "another real path there (%s), where the engine would not find the conversation" % there["temp_is"]})
    return out


def large(root, found):
    """[[folder, bytes, files]] of what makes a unit large, the smallest folders that say it: what the caller may name in
    `without`."""
    size = {}
    for rel, what in found.items():
        if what[0] == "f":
            while "/" in rel:
                rel = rel.rsplit("/", 1)[0]
                row = size.setdefault(rel, [0, 0])
                row[0] += what[1].st_size
                row[1] += 1
    big = {rel: row for rel, row in size.items() if row[0] >= LARGE}
    said = {rel.rsplit("/", 1)[0] for rel, row in big.items() if "/" in rel and row[0] > 0.8 * big[rel.rsplit("/", 1)[0]][0]}
    rows = sorted(((row[0], rel, row[1]) for rel, row in big.items() if rel not in said), reverse=True)
    return [[at(root, rel), n, files] for n, rel, files in rows[:10]]


def go(session, op, link, last, config=None, options=None, progress=None, cancelled=None, rate=None, leave=()):
    began = time.monotonic()
    with Lock(os.path.join(cargo_dir(op), "source.lock")):
        source = Source(session, op, config, options)
        if source.kept["final"] and not last:
            raise Refused("the last pass of this move was made already")
        found = source.finder().find()
        if not any(u["key"] == "transcript" for u in found["units"]):
            raise Refused("there is no conversation of %s on this machine" % session)
        let_be(found, leave)
        p = None
        try:
            with far_end(link, cancelled, counted(progress, began), rate) as far:
                far.call({"do": "start", "op": op, "session": session, "calm": not last})
                look_again(source, far, found)
                p = Pass(source, far, last)
                states = p.run(found)
                out = {"sent": far.sent, "read": p.read, "files": p.files}
                if last:
                    sealed = seal(source, far, found, states)
                    selected = {u["path"] for u in source.kept["units"].values()}
                    out.update(sealed, selected=sorted(selected),
                               dropped=[(x["path"], x["why"]) for x in found["left"] if x["path"] not in selected])
                else:
                    out["meanwhile"] = p.meanwhile()
                    out["moved"] = [u for u, _ in source.finder().transcripts()[:1]] != [u["path"] for u in found["units"] if u["key"] == "transcript"]
        finally:
            if p:   # and the connection closed: what it still answers is written down too
                source.save()
        out.update(seconds=round(time.monotonic() - began, 2), notes=p.notes[:200])
        return out


def let_be(found, paths):
    """`paths` are no part of the cargo, whether they are here or not: at the other end they are neither replaced nor
    taken away nor compared."""
    for path in {os.path.join(real(os.path.dirname(p)), os.path.basename(p)) for p in paths}:
        for u in found["units"]:
            rel = os.path.relpath(path, u["path"])
            if u["shape"] == "files":
                u["only"] = [r for r in u["only"] if r != rel]
            elif u["shape"] == "tree" and finding.inside(path, u["path"]):
                u["except"] = u.get("except", []) + [rel]
        found["units"] = [u for u in found["units"] if u["shape"] != "file" or u["path"] != path]


def look_again(source, far, found):
    """Only a unit selected on the preceding pass can skip its look. In particular, a folder
    left behind then may be clear now, or a launch option may have begun to name it. A folder
    outside the session's own that nobody named is looked at every time: another session may
    have put something in its way since, and that folder then stays behind, not the session."""
    looked, named = set(source.kept["looked"]), set(map(real, (source.kept["options"] or {}).get("with", ())))
    new = {u["key"] for u in found["units"] if u["key"] not in looked or optional(u) and u["path"] not in named}
    if new:
        said = ask_look(source, far, found, new)
        refused, dropped = weigh(source, found, said, new)
        refused += [{"path": u["path"], "why": why} for u, why in dropped if u["key"] in looked and u["path"] in named]
        if refused:
            raise Refused("%s %s%s" % (refused[0]["path"], refused[0]["why"],
                                       " (and %d more like it)" % (len(refused) - 1) if len(refused) > 1 else ""))
        out = {u["key"] for u, _ in dropped}
        found["left"].extend({"path": u["path"], "why": why} for u, why in dropped)
        found["units"] = [u for u in found["units"] if u["key"] not in out]
    source.kept["looked"] = sorted(u["key"] for u in found["units"])


def seal(source, far, found, states):
    """The far end holds everything, held against what the last pass read, and has judged that it can put it in place."""
    digests = {key: [len(source.entries(key)), digest(source.entries(key))] for key in source.kept["units"]}
    said = far.call({"do": "seal", "digests": digests, "worktrees": [states[w["path"]] for w in found["worktrees"]]})
    if said["conflicts"]:
        _, path, why = said["conflicts"][0]
        raise Refused("%s %s at the other end%s" % (path, why, " (and %d more like it)" % (len(said["conflicts"]) - 1) if len(said["conflicts"]) > 1 else ""))
    source.kept["final"] = {"when": time.time(), "worktrees": list(states.values()), "steps": said["steps"]}
    whole = digest({key: ["l", d[1]] for key, d in digests.items()})
    return {"entries": sum(n for n, _ in digests.values()), "digest": whole}


def copy(session, op, link, config=None, options=None, progress=None, cancelled=None, rate=None):
    """One pass: {sent, read, files, seconds, meanwhile, moved, notes}. `meanwhile` is what the next pass has at least,
    `moved` that the conversation changed folder during this one. `rate`, bytes a second, leaves room on the link."""
    return anew(lambda: go(session, op, link, False, config, options, progress, cancelled, rate))


def final(session, op, link, progress=None, cancelled=None, leave=()):
    """The last pass, after `fence`. What it returns is proved: the far end's copy equals what was read here. `leave`:
    absolute paths of files that stay at the other end as they are, whatever is here of them and whatever an earlier
    pass sent: a command that machine still runs writes its output there, and a file put in its place would cut it off.
    The last call's list holds. `selected` and `dropped` (path, why) name what came and stayed on this pass."""
    return go(session, op, link, True, None, None, progress, cancelled, leave=leave)


# ------------------------------------------------------------------ the fence

def fence(session, op, config=None):
    """The conversation and the job record renamed into `$SMINOS_HOME/moved/<session>/<op>/`: without them nothing here
    can start the session (D8). To be called once its process is gone; called again, it takes what appeared since, and
    names that under `again`."""
    kept = read_json(os.path.join(cargo_dir(op), "source.json")) or {}
    finder = finding.Finder(session, None, config or kept.get("config"))
    path = finding.fence_file(session, op)
    root = os.path.dirname(path)
    rec = read_json(path) or {"session": session, "op": op, "when": time.time(), "moves": []}
    paths = [p for p, _ in finder.transcripts()]
    job = os.path.join(finder.config, "jobs", session[:8])
    if finder.job()[0] or any(src.startswith(job + "/") for src, _ in rec["moves"]):
        paths += [os.path.join(job, n) for n in sorted(os.listdir(job)) if n in finding.RECORD or n.startswith(("adopt.json", "state.json"))]
    taken, again = {dst for _, dst in rec["moves"]}, []
    for src in paths:
        dst = os.path.join(root, os.path.relpath(src, finder.config))
        if any(s == src and not lexists(d) for s, d in rec["moves"]):
            continue   # written down before a crash and not yet done
        while dst in taken:
            dst += ".again"
            again.append(src)
        taken.add(dst)
        rec["moves"].append([src, dst])
    write_json(path, rec)
    for src, dst in rec["moves"]:
        if lexists(src) and not lexists(dst):
            os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
            try:
                os.rename(src, dst)
            except OSError as e:
                raise Refused("%s could not be set aside: %s" % (src, e.strerror))
    return {"moved": rec["moves"], "again": sorted(set(again))}


def unfence(session, op):
    """What `fence` set aside is back. Something that took its name meanwhile is set aside in its place, never lost."""
    path = finding.fence_file(session, op)
    rec = read_json(path)
    if rec is None:
        return {"back": [], "aside": []}
    back, aside, seen = [], [], set()
    for src, dst in rec["moves"]:
        first = src not in seen
        seen.add(src)
        if not first or not lexists(dst):
            continue   # `again`: the first is the session's, and may be back since before a crash
        if lexists(src):
            spare = dst + ".in-its-place"
            while lexists(spare):
                spare += "~"
            os.rename(src, spare)
            aside.append(spare)
        os.makedirs(os.path.dirname(src), mode=0o700, exist_ok=True)
        os.rename(dst, src)
        back.append(src)
    os.unlink(path)
    for base, _, _ in sorted(os.walk(os.path.dirname(path)), reverse=True):
        with contextlib.suppress(OSError):
            os.rmdir(base)
    return {"back": back, "aside": aside}


# ------------------------------------------------------------ after the last pass

def changed_since(op, folders=None):
    """Files under `folders` (of the whole cargo without them) that were written, made or deleted here after the last
    pass read them: [{path, what, bytes}]. Under a folder that did not travel, by the time of the last pass."""
    source, final_ = departed(op)
    out, folders = [], [real(f) for f in folders] if folders else None
    units = [u for u in source.kept["units"].values() if u["kind"] not in ("transcript", "record", "gitdir")]
    wanted = lambda path: folders is None or any(finding.inside(path, f) for f in folders)
    for u in units:
        if folders is not None and not any(finding.inside(u["path"], f) or finding.inside(f, u["path"]) for f in folders):
            continue
        unread = []
        found, have = walk(u, src_of(u), unread), source.entries(u["key"])
        out += [{"path": at(u["path"], rel), "what": "not to be looked at", "bytes": 0} for rel in unread if wanted(at(u["path"], rel))]
        for rel in sorted(set(found) | set(have)):
            what, e, path = found.get(rel), have.get(rel), at(u["path"], rel)
            if not wanted(path) or (what or e)[0] == "d" or what and tells(what, e):
                continue
            if what and e and what[0] == "f" and e[0] == "f" and what[1].st_size == e[2] and file_id(at(src_of(u), rel))[0] == e[4]:
                continue
            out.append({"path": path, "what": "deleted" if what is None else "made" if e is None else "changed",
                        "bytes": what[1].st_size if what and what[0] == "f" else 0})
    for f in folders or ():
        if any(finding.inside(f, u["path"]) for u in units):
            continue
        unread = []
        for rel, what in walk({"kind": "outside", "shape": "tree", "except": [os.path.relpath(u["path"], f) for u in units if u["path"].startswith(f + "/")]}, f, unread).items():
            if what[0] == "f" and what[1].st_mtime > final_["when"]:
                out.append({"path": at(f, rel), "what": "changed", "bytes": what[1].st_size})
        out += [{"path": at(f, rel), "what": "not to be looked at", "bytes": 0} for rel in unread]
    return sorted(out, key=lambda r: r["path"])


def departed(op):
    kept = read_json(os.path.join(cargo_dir(op), "source.json"))
    if not kept or not kept["final"]:
        raise Refused("no session left this machine by the move %s" % op)
    return Source(kept["session"], op), kept["final"]


def settle(op, remote=None):
    """After the commit, at either end: a record of what the move left here or put here, which lets a later move bring
    it up to date; and the other machine's clones as remotes, `remote` being {name, host} of it."""
    if read_json(os.path.join(cargo_dir(op), "meta.json")):
        return landing.settle(op, remote)
    source, last = departed(op)
    git = {w["path"]: landing.git_record(w) for w in last["worktrees"]}
    for key, unit in source.kept["units"].items():
        landing.keep_known(unit, source.entries(key), "left", op, source.session, git.get(unit.get("top")))
    return {"settled": True, "remotes": landing.add_remotes([(w["repo"], w["repo_there"]) for w in last["worktrees"]], remote)}


def clean(op, kept=False):
    """What is still here of a move that is over. At the machine the session left, its copy too: its conversation, job
    record and own folders, as far as they are what the move left and no other session links into them. Worktrees and
    folders outside stay: others use them. With `kept`, by a person's word, also what the move keeps for somebody here."""
    if kept:
        landing.clean_kept(op)
    if read_json(os.path.join(cargo_dir(op), "meta.json")):
        return landing.clean(op)
    gone = read_json(os.path.join(cargo_dir(op), "source.json"))
    if gone is None:
        return {"cleaned": False}
    out = {"cleaned": True, "removed": [], "stays": []}
    fenced = finding.fence_file(gone["session"], op)
    if gone["final"] and lexists(fenced):
        source = Source(gone["session"], op)
        for unit in gone["units"].values():
            if unit["kind"] not in ("folder", "job", "tmp", "env", "history", "tasks", "images") or not lexists(unit["path"]):
                continue
            rec = landing.known_of(unit)
            why = None
            if real(unit["path"]) != unit["path"]:
                why = "leads to another place now"
            elif rec is None or rec["op"] != op or rec["side"] != "left":
                why = "is no longer what this move left"
            elif landing.Here(unit, source.session).drift():
                why = "changed since the move"
            elif unit["kind"] == "folder" and linked_into(source.finder(), unit["path"]):
                why = "another session goes on from it"
            if why:
                out["stays"].append([unit["path"], why])
                continue
            if unloaded(unit, rec["entries"]):
                out["stays"].append([unit["path"], "holds more than what the move left"])
            else:
                out["removed"].append(unit["path"])
            remove(landing.known_file(unit))
        odd = written_since(source, fenced)
        out["stays"] += odd
        if not odd:
            remove(os.path.dirname(fenced))
            out["removed"].append(os.path.dirname(fenced))
    remove(cargo_dir(op))
    return out


def written_since(source, fenced):
    """[[path, why]] behind a fence of all that is not, to the byte, what the last pass read of it: something held it
    open and wrote on, or it never travelled."""
    known, out = {}, []
    for unit in source.kept["units"].values():
        if unit["kind"] in ("transcript", "record"):
            known.update({at(unit["path"], rel): e for rel, e in source.entries(unit["key"]).items()})
    known = {dst: known.get(src) for src, dst in read_json(fenced)["moves"]}
    closed = lambda e: out.append([e.filename, "could not be looked through"])
    for base, dirs, names in os.walk(os.path.dirname(fenced), onerror=closed):
        for path in (os.path.join(base, n) for n in names + [d for d in dirs if os.path.islink(os.path.join(base, d))]):
            if path == fenced or os.path.basename(path).startswith("adopt.json"):
                continue
            e, now = known.get(path), look_at(path)
            if e is None:
                out.append([path, "did not travel"])
            elif now and not unchanged(path, now, e):
                out.append([path, "was written to after the last pass read it"])
    return sorted(out)


def unloaded(unit, entries):
    """The files of a left copy removed, each by its name: what never travelled (a worktree inside, a folder left out as
    asked) is not the copy's. Returns whether something is left."""
    folders = []
    for rel, e in entries.items():
        path = at(unit["path"], rel)
        if e[0] == "d":
            folders.append(rel)
        elif real(os.path.dirname(path)) == os.path.dirname(path):
            now = look_at(path)
            if now and unchanged(path, now, e):
                os.unlink(path)
    for rel in sorted(folders, key=lambda r: -r.count("/")) + [""]:
        with contextlib.suppress(OSError):
            os.rmdir(at(unit["path"], rel))
    return lexists(unit["path"])


def linked_into(finder, folder):
    """Whether another session's agents, those of its workflows too, point into this one's folder. What cannot be looked
    through may."""
    bad = []
    for d in finder.slug_dirs():
        for base, dirs, names in os.walk(d, onerror=bad.append):
            if base == d:
                dirs[:] = [n for n in dirs if os.path.join(d, n) != folder]
            elif os.path.dirname(base) == d:
                dirs[:] = [n for n in dirs if n == "subagents"]
            elif any(os.path.islink(p) and finding.inside(real(p), folder) for p in (os.path.join(base, n) for n in dirs + names)):
                return True
    return bool(bad)


# ------------------------------------------------------------------- the verb

def main(argv=None):
    """`sminos move-cargo`: the far end of a connection, frames on stdin and stdout. Private: `moves/far` runs it."""
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        sys.stderr.write("sminos move-cargo takes no arguments: it is the far end of `sminos move`\n")
        return 2
    return landing.main()


if __name__ == "__main__":
    sys.exit(main())
