#!/usr/bin/env python3
"""The upload pass's read of a hot own writer (`HubLog.events_past`, M7 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md):

- Equivalence: after every kind of change to a writer file — appends, seqs
  out of order, a torn line completed, a shrink, an atomic replacement, a
  rewrite in place, a file gone, universal newlines and undecodable bytes —
  and for any `sent` (raised, lowered by a resend, past the end), its events
  past `sent` are today's whole read's, in its order; and `uploads` draws the
  same frames with the index as with a whole read of each file (WholeRead).
- The same for `append_verbatim`'s look for the event held at a position the
  file has (an echo of an own event): the event it finds and its outcome are
  the whole read's (its look with no indexes).
- Flatness: a draw after an append, an echo of a recent event and a replay
  of old events read a bounded check, not the writer's history.
Hermetic: every test has its own SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_upload_read.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import random
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smu.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0",
                  DAEMON_HOST="testhost")
sys.path.insert(0, str(SCRIPTS))

import sminos  # noqa: E402
import sminos_hublog as hublog  # noqa: E402

SIDS = ["%08d-1111-4111-8111-%012d" % (i, i) for i in range(1, 4)]
WRITERS = ["testhost/" + s for s in SIDS]


class Store:
    """A hub project's log with this machine's writers, written by hand as sminos writes them."""

    def __init__(self, test, rng):
        self.rng = rng
        home = tempfile.mkdtemp(dir=BASE)
        test.addCleanup(shutil.rmtree, home, True)
        self.project = sminos.Project("p-1", "p", "", home, os.path.join(home, "projects", "p-1"))
        self.log = os.path.join(self.project.home, "log")
        os.makedirs(self.log)
        self.seq = {}

    def path(self, writer):
        return os.path.join(self.log, writer.replace("/", ".") + ".jsonl")

    def line(self, writer):
        rng = self.rng
        seq = self.seq.get(writer, 0) + 1
        if rng.random() < 0.05:
            seq = rng.randint(1, seq)   # a seq out of order: the read is exact for any order
        self.seq[writer] = max(seq, self.seq.get(writer, 0))
        e = {"ts": "2026-12-15T10:00:%02d.000Z" % rng.randint(0, 59), "writer": writer, "seq": seq,
             "kind": rng.choice(["say", "state", "joined"]), "session": writer.split("/")[1],
             "text": "x" * rng.randint(0, 120)}
        raw = json.dumps(e).encode()
        r = rng.random()
        if r < 0.04:
            return raw + b"\r\n"
        if r < 0.06:
            return raw + b"\r" + json.dumps(dict(e, seq=seq + 1)).encode() + b"\n"
        if r < 0.09:
            return b"not json\n" + raw + b"\n"
        if r < 0.11:
            return raw[:-1] + b',"y":"\xe2\x82"}\n'
        if r < 0.13:
            return raw.replace(b', "seq"', b',\r"seq"', 1) + b"\n"   # a `\r` a reader splitting at newlines alone keeps
        return raw + b"\n"

    def append(self, writer, data):
        with open(self.path(writer), "ab") as f:
            f.write(data)

    def mutate(self, writer, check, writers_only=False):
        """One change to the writer's file; `writers_only`: only what a writer does to it unread (appends, a
        torn line completed, an atomic replacement, removal), the shapes a read must catch only at its next look
        (a shrink, a rewrite in place) left to the fuzz that looks after every change."""
        rng = self.rng
        path = self.path(writer)
        size = os.path.getsize(path) if os.path.exists(path) else 0
        op = rng.random()
        if writers_only and 0.7 <= op < 0.94 and not 0.76 <= op < 0.82:
            op = 0.0
        if op < 0.6 or not size:
            self.append(writer, b"".join(self.line(writer) for _ in range(rng.randint(1, 8))))
        elif op < 0.7:
            line = self.line(writer)
            cut = rng.randint(1, len(line) - 1)
            self.append(writer, line[:cut])
            check()
            self.append(writer, line[cut:])
        elif op < 0.76:
            with open(path, "r+b") as f:   # a shrink, grown back past its size unread sometimes
                f.truncate(rng.randint(0, size - 1))
            if rng.random() < 0.5:
                self.append(writer, b"".join(self.line(writer) for _ in range(rng.randint(1, 12))))
        elif op < 0.82:
            with open(path, "rb") as f:
                lines = f.read().split(b"\n")
            rng.shuffle(lines)
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(b"\n".join(lines) + self.line(writer))
            os.replace(tmp, path)
        elif op < 0.88:
            # A rewrite in place, its size kept, the mtime moved as a write moves it.
            with open(path, "rb") as f:
                data = bytearray(f.read())
            st = os.stat(path)
            at = data.find(b'"seq": ', rng.randint(0, size - 1))
            if at >= 0 and data[at + 7:at + 8].isdigit():
                data[at + 7] = ord("9") if data[at + 7] != ord("9") else ord("1")
            else:
                data[rng.randint(0, size - 1)] = ord("x")
            with open(path, "r+b") as f:
                f.write(bytes(data))
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        elif op < 0.94:
            # A rewrite in place that grew, within the first bytes or just before the last newline.
            with open(path, "rb") as f:
                data = bytearray(f.read())
            end = data.rfind(b"\n") + 1
            at = rng.randint(0, min(size, 200) - 1) if rng.random() < 0.5 or not end else \
                rng.randint(max(0, end - 32), end - 1)
            data[at] = ord("x") if data[at] != ord("x") else ord("y")
            with open(path, "wb") as f:
                f.write(bytes(data) + self.line(writer))
        elif op < 0.97:
            os.unlink(path)
        else:
            self.append(writer, self.line(writer))
            os.utime(path, ns=(1, 1))   # a cold file


def whole(path, sent):
    """The reference: the writer's file read whole, its events past `sent` (what events_past is held to)."""
    return [e for e in hublog.read_events(path) if e["seq"] > sent]


class WholeRead(hublog.HubLog):
    """A HubLog whose upload draw reads each writer file whole: the reference `uploads` is held to."""

    def events_past(self, path, sent):
        return whole(path, sent)


class Equivalence(unittest.TestCase):

    def fuzz(self, mark, seeds):
        before = None
        for seed in seeds:
            rng = random.Random(seed)
            store = Store(self, rng)
            hl = hublog.HubLog(store.project, {"key": None, "machine": "testhost"})
            before = before or dict(hl.read_stats)

            def check():
                for w in WRITERS:
                    path = store.path(w)
                    top = store.seq.get(w, 0)
                    for sent in {0, top, top - 1, rng.randint(-1, top + 2), rng.randint(0, top)}:
                        self.assertEqual(hl.events_past(path, sent), whole(path, sent), (seed, w, sent))
            with self.subTest(seed=seed), mock.patch.object(hublog, "UPLOAD_MARK", mark):
                check()
                for _ in range(rng.randint(30, 90)):
                    store.mutate(rng.choice(WRITERS), check)
                    check()
                self.assertTrue(all(len(i.offs) > 1 for i in hl.indexes.values() if i.end > 4 * mark) or mark > 1000)

    def test_fuzz_dense_checkpoints(self):
        self.fuzz(256, range(40))

    def test_fuzz_default(self):
        self.fuzz(hublog.UPLOAD_MARK, range(40, 60))

    def test_unreadable_file_reads_nothing_as_today(self):
        if os.geteuid() == 0:
            self.skipTest("root reads every file")
        store = Store(self, random.Random(1))
        w = WRITERS[0]
        store.append(w, b"".join(store.line(w) for _ in range(20)))
        hl = hublog.HubLog(store.project, {"key": None, "machine": "testhost"})
        self.assertEqual(hl.events_past(store.path(w), 3), whole(store.path(w), 3))
        os.chmod(store.path(w), 0)
        try:
            self.assertEqual(hl.events_past(store.path(w), 3), [])
            self.assertNotIn(store.path(w), hl.indexes)
        finally:
            os.chmod(store.path(w), 0o644)
        self.assertEqual(hl.events_past(store.path(w), 3), whole(store.path(w), 3))

    def test_uploads_draw_the_same_frames(self):
        """uploads with the index and with each file read whole (WholeRead), over the same files and the same `sent`
        (raised by what was drawn, lowered as a resend lowers it, a stuck writer left out), the files changed
        between draws as writers change them."""
        for seed in range(15):
            rng = random.Random(seed)
            store = Store(self, rng)
            hls = [cls(store.project, {"key": None, "machine": "testhost"}) for cls in (hublog.HubLog, WholeRead)]
            for hl in hls:
                hl.have = {}
            with self.subTest(seed=seed), mock.patch.object(hublog, "UPLOAD_MARK", 512):
                for _ in range(40):
                    w = rng.choice(WRITERS)
                    store.mutate(w, lambda: None, writers_only=True)
                    if rng.random() < 0.15:
                        sent = rng.randint(0, store.seq.get(w, 0))
                        for hl in hls:
                            hl.sent[w] = sent   # a resend
                    if rng.random() < 0.05:
                        for hl in hls:
                            hl.stuck.add(w)
                    drawn = []
                    for hl in hls:
                        got = list(hl.uploads())
                        for _, reach in got:
                            hl.sent.update(reach)
                        drawn.append(got)
                    self.assertEqual(drawn[0], drawn[1])


class Echoes(unittest.TestCase):
    """append_verbatim's `present` look, with a HubLog's indexes and with none (the file read whole)."""

    def look(self, project, e, indexes, stats):
        found = []

        def same(held, arriving):
            found.append(held)
            return held == arriving
        outcome = hublog.append_verbatim(project, dict(e), (), same, indexes, stats)
        return outcome, found

    def test_fuzz(self):
        for seed in range(40):
            rng = random.Random(seed)
            store = Store(self, rng)
            hl = hublog.HubLog(store.project, {"key": None, "machine": "testhost"})

            def check():
                for w in WRITERS:
                    path = store.path(w)
                    try:
                        with open(path, "rb") as f:
                            last = sminos._last_seq(f)
                    except FileNotFoundError:
                        continue
                    held = hublog.read_events(path)
                    for _ in range(4):
                        seq = rng.randint(1, last) if last else 0
                        if seq < 1:
                            break
                        e = next((x for x in held if x["seq"] == seq), None) if rng.random() < 0.7 else None
                        e = dict(e, writer=w) if e is not None else {"ts": "2026-12-15T10:00:00.000Z", "writer": w,
                                                                     "seq": seq, "kind": "say", "session": "x"}
                        size = os.path.getsize(path)
                        want = self.look(store.project, e, None, None)
                        got = self.look(store.project, e, hl.indexes, hl.read_stats)
                        self.assertEqual(got, want, (seed, w, seq))
                        self.assertEqual(os.path.getsize(path), size, "a look appends nothing")
            with self.subTest(seed=seed), mock.patch.object(hublog, "UPLOAD_MARK", 256):
                check()
                for _ in range(rng.randint(20, 60)):
                    store.mutate(rng.choice(WRITERS), check)
                    check()

    def test_old_events_stop_at_the_wanted_line(self):
        store = Store(self, random.Random(1))
        w = "other/" + SIDS[0]
        events = [{"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": i, "kind": "say",
                   "text": "x" * 900} for i in range(1, 2049)]
        store.append(w, b"".join(json.dumps(e).encode() + b"\n" for e in events))
        hl = hublog.HubLog(store.project, {"machine": "testhost"})
        hl.have = {}

        def replay(start, count):
            before = hl.read_stats["bytes"]
            frame = [{"event": e, "signer": {"kind": "machine"}} for e in events[start:start + count]]
            self.assertEqual(hl.take(frame), (0, []))
            return hl.read_stats["bytes"] - before

        # Even a cold replay from the start has no need for the rest of the log.
        self.assertLess(replay(0, 1), 2048)
        replay(len(events) - 1, 1)   # index through the end
        self.assertEqual(list(hl.uploads()), [])   # an upload pass between frames, no own writer
        self.assertLess(replay(700, 1), hublog.UPLOAD_MARK + 2048)
        with mock.patch.object(sminos, "_last_seq", wraps=sminos._last_seq) as tail:
            self.assertLess(replay(300, 100), hublog.UPLOAD_MARK + 100 * 1100)
            self.assertEqual(tail.call_count, 1)

    def test_late_event_after_an_early_high_seq(self):
        store = Store(self, random.Random(1))
        w = WRITERS[0]
        hl = hublog.HubLog(store.project, {"machine": "testhost"})

        def event(seq, text="first"):
            return {"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": seq, "kind": "say", "text": text}

        events = [event(4000), *(event(i) for i in range(1, 4000)), event(3000, "second"), event(4001)]
        store.append(w, b"".join(json.dumps(e).encode() + b"\n" for e in events))
        self.assertEqual(hl.events_past(store.path(w), 4000), [event(4001)])
        for seq in (3000, 4000):
            before = hl.read_stats["bytes"]
            self.assertEqual(self.look(store.project, event(seq), hl.indexes, hl.read_stats), ("present", [event(seq)]))
            self.assertLess(hl.read_stats["bytes"] - before, hublog.UPLOAD_MARK + 512)

    def test_one_writer_run(self):
        os.makedirs(sminos.root(), exist_ok=True)
        store = Store(self, random.Random(1))
        w = WRITERS[0]
        hl = hublog.HubLog(store.project, {"machine": "testhost"})

        def wrap(seq, text="original"):
            return {"event": {"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": seq, "kind": "say",
                              "text": text}, "signer": {"kind": "machine"}}

        store.append(w, b'{"torn":')
        kept = []
        with mock.patch.object(sminos, "_last_seq", wraps=sminos._last_seq) as tail:
            self.assertEqual(hl.take([wrap(i) for i in (1, 2, 1, 2, 4, 3)], kept), (3, []))
            self.assertEqual(tail.call_count, 1)
        self.assertEqual([e["seq"] for e in kept], [1, 2, 3])
        # A refusal spends under the same writer lock. It must neither deadlock
        # nor spend an own event already held, and a later event can pass a tombstone.
        appended, refused = hl.take([wrap(1), wrap(2, "changed"), wrap(2), {**wrap(4), "signer": None},
                                     wrap(5)], kept)
        self.assertEqual(appended, 1)
        self.assertEqual([r["reason"] for r in refused], ["conflict", "bad-shape"])
        self.assertEqual(hl.spent(), {w: {4}})
        self.assertEqual(hl.unreported(), refused)
        self.assertEqual([e["seq"] for e in kept], [1, 2, 3, 5])
        self.assertEqual(hublog.read_events(store.path(w)), kept)

    def per_echo(self, n, echoes=200):
        store = Store(self, random.Random(n))
        w = WRITERS[0]
        events = [{"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": i, "kind": "say", "session": SIDS[0],
                   "text": "a message, " * 6} for i in range(1, n + 1)]
        store.append(w, b"".join(json.dumps(e).encode() + b"\n" for e in events))
        hl = hublog.HubLog(store.project, {"key": None, "machine": "testhost"})
        hublog.append_verbatim(store.project, dict(events[-1]), (), hl.same, hl.indexes, hl.read_stats)
        before = dict(hl.read_stats)
        cpu = time.process_time()
        for i in range(echoes):
            # Each echo after its upload: the writer appended, the upload went up, its echo came down.
            e = {"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": n + i + 1, "kind": "say", "session": SIDS[0],
                 "text": "a message, " * 6}
            store.append(w, json.dumps(e).encode() + b"\n")
            self.assertEqual(hublog.append_verbatim(store.project, dict(e), (), hl.same, hl.indexes, hl.read_stats),
                             "present")
        cpu = time.process_time() - cpu
        moved = {k: hl.read_stats[k] - before[k] for k in before}
        return moved["bytes"] / echoes, moved["whole"], cpu / echoes

    def test_flat(self):
        small = self.per_echo(1000)
        large = self.per_echo(10000)
        self.assertEqual((small[1], large[1]), (0, 0))
        self.assertLess(large[0], 1.5 * small[0], (small, large))
        self.assertLess(large[2], 3 * small[2] + 0.0005, (small, large))   # CPU: generous, for loaded runners
        print("append_verbatim per echo: bytes %.0f / %.0f, cpu %.1f / %.1f us (1k / 10k)"
              % (small[0], large[0], small[2] * 1e6, large[2] * 1e6), file=sys.stderr)


class Flat(unittest.TestCase):

    def per_draw(self, n, draws=200):
        rng = random.Random(n)
        store = Store(self, rng)
        w = WRITERS[0]
        lines = []
        for _ in range(n):
            store.seq[w] = store.seq.get(w, 0) + 1
            lines.append(json.dumps({"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": store.seq[w],
                                     "kind": "say", "session": SIDS[0], "text": "a message, " * 6}).encode() + b"\n")
        store.append(w, b"".join(lines))
        hl = hublog.HubLog(store.project, {"key": None, "machine": "testhost"})
        hl.have = {}

        def draw():
            got = list(hl.uploads())
            for _, reach in got:
                hl.sent.update(reach)
            return got
        draw()
        self.assertEqual(hl.sent[w], n)
        before = dict(hl.read_stats)
        cpu = time.process_time()
        for _ in range(draws):
            store.seq[w] += 1
            store.append(w, json.dumps({"ts": "2026-12-15T10:00:00.000Z", "writer": w, "seq": store.seq[w],
                                        "kind": "say", "session": SIDS[0], "text": "a message, " * 6}).encode() + b"\n")
            got = draw()
            self.assertEqual([e["seq"] for e in got[0][0]["events"]], [store.seq[w]])
        cpu = time.process_time() - cpu
        moved = {k: hl.read_stats[k] - before[k] for k in before}
        return moved["bytes"] / draws, moved["whole"], cpu / draws

    def test_flat(self):
        small = self.per_draw(1000)
        large = self.per_draw(10000)
        self.assertEqual((small[1], large[1]), (0, 0))
        self.assertLess(large[0], 1.5 * small[0], (small, large))
        self.assertLess(large[2], 3 * small[2] + 0.0005, (small, large))   # CPU: generous, for loaded runners
        print("uploads per draw: bytes %.0f / %.0f, cpu %.1f / %.1f us (1k / 10k)"
              % (small[0], large[0], small[2] * 1e6, large[2] * 1e6), file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
