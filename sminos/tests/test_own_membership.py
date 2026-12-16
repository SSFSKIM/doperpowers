#!/usr/bin/env python3
"""A session's membership as the delivery path reads it from its own writer
files (`sminos.own_membership`, M7 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md):

- Equivalence: after every kind of change to a session's own files — appends
  across its plain file and its audience streams in any ts order, a clock gone
  back, a torn line completed, a shrink, an atomic replacement, a rewrite in
  place, a file gone, files under this machine's former names — its answer is
  the membership events of `sminos._own_events` from the last `joined` on,
  in its order (and a subsequence of those before it), and
  `latest_membership` / `in_effect` of each agree.
- Flatness: a call after an append reads the appended bytes and a bounded
  check, not the writer's history: bytes read per call do not grow with it.
- SMINOS_OWN_READ=whole is today's read.
Hermetic: every test has its own SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_own_membership.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smo.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "SMINOS_OWN_READ"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0",
                  DAEMON_HOST="testhost")
sys.path.insert(0, str(SCRIPTS))

import sminos  # noqa: E402
import sminos_threads  # noqa: E402

SID = "00000001-1111-4111-8111-000000000001"
OTHER = "00000002-1111-4111-8111-000000000002"
STREAMS = ["testhost/%s~%016x" % (SID, i) for i in (1, 2)]
FORMER = ("oldname", "older")


class Store:
    """A project whose session SID writes under this machine's name now (a plain file and two audience streams)
    and under two former names, written by hand as sminos and older copies write them."""

    def __init__(self, test, rng, former=True):
        self.rng = rng
        home = tempfile.mkdtemp(dir=BASE)
        test.addCleanup(shutil.rmtree, home, True)
        self.project = sminos.Project("p-1", "p", "", home, os.path.join(home, "projects", "p-1"))
        self.log = os.path.join(self.project.home, "log")
        os.makedirs(self.log)
        with open(os.path.join(self.project.home, "streams.json"), "w") as f:
            json.dump({w: ["m-%d" % i] for i, w in enumerate(STREAMS)}, f)
        # The caches forgotten first: forget_caches resets the identity (_SELF), which would undo the patch.
        sminos.forget_caches()
        sminos._OWN_FILES.clear()
        identity = ("testhost", {n: frozenset({SID}) for n in FORMER} if former else {})
        patch = mock.patch.object(sminos, "_SELF", identity)
        patch.start()
        test.addCleanup(patch.stop)
        test.assertEqual(sminos.machine_identity(), identity)
        self.writers = ["testhost/" + SID, *STREAMS] + (["%s/%s" % (n, SID) for n in FORMER] if former else [])
        self.seq, self.clock = {}, {}

    def path(self, writer):
        return os.path.join(self.log, writer.replace("/", ".") + ".jsonl")

    def ts(self, writer):
        t = self.clock.get(writer, 1000) + self.rng.randint(0, 4)
        if self.rng.random() < 0.15:
            t -= self.rng.randint(1, 300)   # this writer's clock went back
        self.clock[writer] = t
        # Few distinct values, so equal ts across files (heapq.merge's tie-break by file) come often.
        return "2026-12-15T10:%02d:%02d.%01dZ" % (t // 600 % 60, t // 10 % 60, t % 10)

    def event(self, writer):
        kind = self.rng.choice(["joined", "joined", "retired", "retired", "say", "say", "state", "renamed"])
        self.seq[writer] = self.seq.get(writer, 0) + 1
        e = {"ts": self.ts(writer), "writer": writer, "seq": self.seq[writer], "kind": kind, "session": SID}
        if kind == "joined":
            e.update(alias=self.rng.choice(["ann", "bob"]), thread=self.rng.choice(["t-1", "t-2", ""]))
        elif kind == "retired":
            e["reason"] = self.rng.choice(["ended", "retire", "moved"])
        return e

    def line(self, writer):
        e = self.event(writer)
        raw = json.dumps(e).encode()
        r = self.rng.random()
        if r < 0.05:
            return raw + b"\r\n"
        if r < 0.08:
            return b"not json\n" + raw + b"\n"
        if r < 0.1:
            return raw[:-1] + b',"x":"\xe2\x82"}\n'   # undecodable bytes, replaced as today's reader replaces them
        return raw + b"\n"

    def append(self, writer, data):
        with open(self.path(writer), "ab") as f:
            f.write(data)


def truth(project, session):
    sminos._OWN_FILES.clear()
    with mock.patch.dict(os.environ, {"SMINOS_OWN_READ": "whole"}):
        return sminos._own_events(project, session)


class Equivalence(unittest.TestCase):

    def check(self, store):
        whole = sminos._own_events(store.project, SID)
        want = [e for e in whole if e["kind"] in sminos.MEMBERSHIP]
        got = sminos.own_membership(store.project, SID)
        # Every membership event from the last joined on, in the whole read's order; before it, a subsequence.
        last = max((i for i, e in enumerate(want) if e["kind"] == "joined"), default=0)
        self.assertEqual(got[len(got) - (len(want) - last):] if len(want) > last else got[len(got):], want[last:])
        it = iter(want)
        self.assertTrue(all(any(x is y or x == y for y in it) for x in got), (got, want))
        self.assertEqual(sminos.latest_membership(got), sminos.latest_membership(whole))
        self.assertEqual(sminos_threads.in_effect(got), sminos_threads.in_effect(whole))

    def mutate(self, store):
        rng = store.rng
        w = rng.choice(store.writers)
        path = store.path(w)
        op = rng.random()
        size = os.path.getsize(path) if os.path.exists(path) else 0
        if op < 0.55 or not size:
            store.append(w, b"".join(store.line(w) for _ in range(rng.randint(1, 6))))
        elif op < 0.65:
            # A torn line, completed at a later step (or by a later append of whole lines after it).
            line = store.line(w)
            cut = rng.randint(1, len(line) - 1)
            store.append(w, line[:cut])
            self.check(store)
            store.append(w, line[cut:])
        elif op < 0.72:
            with open(path, "r+b") as f:   # a shrink, at a line's end or inside one, and grown back unread sometimes
                f.truncate(rng.randint(0, size - 1))
            if rng.random() < 0.5:
                store.append(w, b"".join(store.line(w) for _ in range(rng.randint(1, 12))))
        elif op < 0.8:
            # An atomic replacement: another inode, its history redone (a release, a copy restored).
            with open(path, "rb") as f:
                data = f.read()
            lines = data.split(b"\n")
            rng.shuffle(lines)
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(b"\n".join(lines) + store.line(w))
            os.replace(tmp, path)
        elif op < 0.9:
            # A rewrite in place, its size kept (a joined no longer one, an alias changed, a byte anywhere), the
            # mtime moved as any write moves it.
            with open(path, "rb") as f:
                data = bytearray(f.read())
            st = os.stat(path)
            subs = [(b'"kind": "joined"', b'"kind": "jxined"'), (b'"alias": "ann"', b'"alias": "bob"')]
            old, new = rng.choice(subs)
            at = data.find(old, rng.randint(0, size - 1))
            if at < 0:
                at = data.find(old)
            if at >= 0:
                data[at:at + len(old)] = new
            else:
                data[rng.randint(0, size - 1)] = ord("x")
            with open(path, "r+b") as f:
                f.write(bytes(data))
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        elif op < 0.93:
            # A rewrite in place that also grew, within the first bytes or the last line before the end (what the
            # read checks; one elsewhere that grows is not seen, as the member layer's cursors do not see it).
            with open(path, "rb") as f:
                data = bytearray(f.read())
            end = data.rfind(b"\n") + 1   # what the last read took whole
            at = rng.randint(0, min(size, 200) - 1) if rng.random() < 0.5 or not end else \
                rng.randint(max(0, end - 32), end - 1)
            data[at] = ord("x") if data[at] != ord("x") else ord("y")
            with open(path, "wb") as f:
                f.write(bytes(data) + store.line(w))
        elif op < 0.96:
            os.unlink(path)
        else:
            with open(path, "ab") as f:   # a cold file grows after a long quiet
                f.write(store.line(w))
            os.utime(path, ns=(1, 1))
        self.check(store)

    def test_fuzz(self):
        before = dict(sminos._OWN_STATS)
        formers = 0
        for seed in range(60):
            rng = random.Random(seed)
            store = Store(self, rng, former=seed % 3 != 0)
            with self.subTest(seed=seed):
                self.check(store)
                for _ in range(rng.randint(20, 80)):
                    self.mutate(store)
                    if seed % 3:
                        # The former names are this machine's, through every check: their files are read.
                        self.assertEqual(set(sminos.machine_identity()[1]), set(FORMER))
                formers += bool(seed % 3) and any(os.path.exists(store.path("%s/%s" % (n, SID))) for n in FORMER)
        self.assertGreater(formers, 20, "files under former names written and read")
        # Both paths taken, the incremental one most often.
        moved = {k: sminos._OWN_STATS[k] - before[k] for k in before}
        self.assertGreater(moved["appends"], 2 * moved["whole"], moved)

    def test_merge_by_rank_is_heapq_merge_by_ts(self):
        """The order claim alone, over every event (not only membership's): merging files by (the highest ts of
        its file up to each event, the file's index, its place in the file) is heapq.merge by ts."""
        import heapq
        for seed in range(2000):
            rng = random.Random(seed)
            files = [[(rng.choice("abcdef"), i, j) for j in range(rng.randint(0, 8))] for i in range(rng.randint(1, 4))]
            want = list(heapq.merge(*files, key=lambda e: e[0]))
            ranked = []
            for f in files:
                top = None
                ranked.append([])
                for e in f:
                    top = e[0] if top is None or e[0] > top else top
                    ranked[-1].append((top, e))
            got = [e for _, e in heapq.merge(*ranked, key=lambda x: x[0])]
            self.assertEqual(got, want, seed)

    def test_unreadable_file_is_left_out_as_today(self):
        """A file there that cannot be opened is left out of today's read (its sites pass no `unread`): the
        same here, and read again once it can be."""
        if os.geteuid() == 0:
            self.skipTest("root reads every file")
        store = Store(self, random.Random(1))
        for w in store.writers:
            store.append(w, b"".join(store.line(w) for _ in range(5)))
        self.check(store)
        path = store.path(store.writers[1])
        os.chmod(path, 0)
        try:
            self.check(store)
            store.append(store.writers[0], store.line(store.writers[0]))
            self.check(store)
        finally:
            os.chmod(path, 0o644)
        self.check(store)

    def test_a_membership_held_under_a_former_name_alone_decides(self):
        """The session's last `joined` is in a file of a name this machine wrote under before it enrolled, its
        files under its name now holding no membership: both reads take it from there."""
        store = Store(self, random.Random(5))
        former = "%s/%s" % (FORMER[0], SID)
        store.seq[former] = 1
        store.append(former, json.dumps({"ts": "2026-12-15T10:00:00.0Z", "writer": former, "seq": 1,
                                         "kind": "joined", "session": SID, "alias": "ann"}).encode() + b"\n")
        now = store.writers[0]
        store.seq[now] = 1
        store.append(now, json.dumps({"ts": "2026-12-15T10:00:01.0Z", "writer": now, "seq": 1, "kind": "say",
                                      "session": SID}).encode() + b"\n")
        self.check(store)
        got = sminos.own_membership(store.project, SID)
        self.assertEqual(sminos.latest_membership(got), "joined")
        self.assertEqual([e["writer"] for e in got], [former])
        self.assertEqual(sminos.latest_membership(truth(store.project, SID)), "joined")

    def test_streams_record_moves(self):
        """A stream left out of streams.json is left out, as today's read leaves it."""
        store = Store(self, random.Random(2))
        for w in store.writers:
            store.append(w, b"".join(store.line(w) for _ in range(5)))
        self.check(store)
        with open(os.path.join(store.project.home, "streams.json"), "w") as f:
            json.dump({STREAMS[0]: ["m-0"]}, f)
        self.check(store)

    def test_threads(self):
        """Delivery workers read on several threads while the session's writer appends."""
        store = Store(self, random.Random(3), former=False)
        stop = threading.Event()
        errors = []

        def reader():
            while not stop.is_set():
                try:
                    sminos.own_membership(store.project, SID)
                except Exception as e:   # pragma: no cover — reported below
                    errors.append(e)

        readers = [threading.Thread(target=reader) for _ in range(4)]
        for t in readers:
            t.start()
        try:
            for _ in range(300):
                w = store.rng.choice(store.writers)
                store.append(w, store.line(w))
        finally:
            stop.set()
            for t in readers:
                t.join()
        self.assertEqual(errors, [])
        self.check(store)

    def test_lever(self):
        store = Store(self, random.Random(4))
        for w in store.writers:
            store.append(w, b"".join(store.line(w) for _ in range(5)))
        with mock.patch.dict(os.environ, {"SMINOS_OWN_READ": "whole"}):
            got = sminos.own_membership(store.project, SID)
        self.assertEqual(got, sminos._own_events(store.project, SID))
        self.assertEqual(sminos._OWN_FILES, {})
        self.assertNotEqual(sminos.own_membership(store.project, SID), got)   # the lever off: membership's alone


class Flat(unittest.TestCase):
    """Per call after an append: the bytes read, and the CPU, at 1k and 10k events in the recipient's own writer."""

    def per_call(self, n, calls=200):
        rng = random.Random(n)
        store = Store(self, rng, former=False)
        w = store.writers[0]
        lines = [store.line(w) for _ in range(n)]
        store.append(w, b"".join(lines))
        for s in STREAMS:
            store.append(s, b"".join(store.line(s) for _ in range(n // 10)))
        sminos.own_membership(store.project, SID)
        before = dict(sminos._OWN_STATS)
        cpu = time.process_time()
        for i in range(calls):
            store.append(w, store.line(w))
            sminos.own_membership(store.project, SID)
        cpu = time.process_time() - cpu
        got = {k: sminos._OWN_STATS[k] - before[k] for k in before}
        return got["bytes"] / calls, got["whole"], cpu / calls

    def test_flat(self):
        small = self.per_call(1000)
        large = self.per_call(10000)
        self.assertEqual(small[1], 0)
        self.assertEqual(large[1], 0)
        self.assertLess(large[0], 1.5 * small[0], (small, large))
        self.assertLess(large[2], 3 * small[2] + 0.0005, (small, large))   # CPU: generous, for loaded runners
        print("own_membership per call: bytes %.0f / %.0f, cpu %.1f / %.1f us (1k / 10k)"
              % (small[0], large[0], small[2] * 1e6, large[2] * 1e6), file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
