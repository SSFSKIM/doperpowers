#!/usr/bin/env python3
"""The projection's member layer (sminos_members), M2 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md:

- Rows from cursors (E3): after every change to a project's writer files —
  appends across writers in any ts order, late imports, a release that
  waited for its writer's head, a torn line completed, a shrink, an atomic
  replacement, a rewrite in place, a file gone — each session's row equals
  today's `sminos._projection` of the whole merged log, in the log's
  order, and only what moved was read (cursors and refolds counted).
- The rest of item 8 (the golden comparison of member rows with view_of)
  is test_members_golden.py.
Hermetic: every test has its own SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_members.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smm.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0",
                  DAEMON_HOST="testhost")
sys.path.insert(0, str(SCRIPTS))

import sminos  # noqa: E402
import sminos_members as M  # noqa: E402

SIDS = ["%08d-1111-4111-8111-%012d" % (i, i) for i in range(1, 7)]
THREADS = ["t-%d" % i for i in range(3)]


def real_order(info):
    """The sessions whose rows are their own (not only a `continues`), in order."""
    empty = sminos.projection_row({}, "x")
    return [s for s, r in info.items() if {k: v for k, v in r.items() if k not in ("continues", "status")}
            != {k: v for k, v in empty.items() if k not in ("continues", "status")} or r.get("status")]


class Store:
    """A project's log directory written by hand, as sminos and older copies write it."""

    def __init__(self, test, rng):
        self.rng = rng
        home = tempfile.mkdtemp(dir=BASE)
        os.environ["SMINOS_HOME"] = home
        sminos.forget_caches()
        self.project = sminos.Project("p-1", "p", "", home, os.path.join(home, "projects", "p-1"))
        self.log = os.path.join(self.project.home, "log")
        os.makedirs(self.log)
        self.seq = {}
        self.clock = {}
        self.logs = M.Logs(home)
        test.addCleanup(shutil.rmtree, home, True)

    def path(self, writer):
        return os.path.join(self.log, writer.replace("/", ".") + ".jsonl")

    def ts(self, writer, back=False, rewind=False):
        """Each writer's clock never goes back (an older copy's, an import's alike); `back`, a writer that
        stays behind the others (a late import, a release of events said earlier): its own last, else a
        start behind every other writer's."""
        now = max(self.clock.values(), default=1000)
        if writer not in self.clock:
            self.clock[writer] = now - self.rng.randint(5, 400) if back else now
        t = self.clock[writer] + self.rng.randint(0, 3)
        if not back:
            t = max(t, now)
        if rewind:
            t = self.clock[writer] - self.rng.randint(1, 300)   # this writer's clock went back
        self.clock[writer] = t
        return "2026-12-13T10:%02d:%02d.%03dZ" % (t // 6000 % 60, t // 100 % 60, t % 100 * 10)

    def event(self, writer, kind, sid, back=False, rewind=False, **f):
        self.seq[writer] = self.seq.get(writer, 0) + 1
        return {"ts": self.ts(writer, back, rewind), "writer": writer, "seq": self.seq[writer], "kind": kind,
                "session": sid, **f}

    def write(self, writer, events, raw=b""):
        with open(self.path(writer), "ab") as f:
            f.write(b"".join(json.dumps(e).encode() + b"\n" for e in events) + raw)
        return self.path(writer)

    def truth(self):
        sminos.forget_caches()
        sminos._LOG_FILES.clear()
        sminos._MERGED.clear()
        return sminos._projection(sminos._store_whole(self.project, "log")[1])

    def mine(self, noted=()):
        for p in noted:
            self.logs.note(p)
        if noted:
            self.logs.drain()
        else:
            self.logs.sync(self.project)
        return self.logs.info(self.project.home)


def random_event(store, rng, writer, sid, back=False, rewind=False):
    kind = rng.choice(["joined", "joined", "retired", "renamed", "state", "titled", "in-charge", "status", "status",
                       "unlisted", "channels", "say"])
    f = {}
    if kind == "joined":
        f = {"alias": rng.choice(["ann", "bob", "cy", ""]), "machine": "testhost", "cwd": "/w"}
        if rng.random() < 0.6:
            f["thread"] = rng.choice(THREADS)
        if rng.random() < 0.3:
            f["by"] = rng.choice(SIDS)
        if rng.random() < 0.2:
            f["origin"] = {"kind": "spawn"}
        if rng.random() < 0.3:
            f["seat"] = "seat-1"
        if rng.random() < 0.3:
            f["policyRev"] = rng.randint(0, 3)
    elif kind == "retired":
        f["reason"] = rng.choice(["ended", "continued", "moved", "replaced", "retire"])
        if f["reason"] == "continued":
            f["to"] = rng.choice(SIDS)
        if f["reason"] == "moved":
            f["project"] = "p-2"
    elif kind == "renamed":
        f = {"alias": rng.choice(["dee", "ann", "eve"]), "name_source": "user"}
    elif kind == "state":
        f = {"state": rng.choice(["idle", "busy", "stopped"]), "policyRev": rng.randint(0, 3)}
    elif kind == "titled":
        f = {"title": rng.choice(["a", "b"])}
    elif kind == "in-charge":
        f = {"source": rng.choice(["set", "derived"]), "text": rng.choice(["x", "y", ""])}
    elif kind == "status":
        f = {"text": rng.choice(["s1", "s2"])}
    elif kind == "unlisted":
        f = {"policyRev": rng.randint(0, 4)}
    elif kind == "channels":
        f = {"channels": [], "thread": rng.choice(THREADS), "op": "set"}
    elif kind == "say":
        # Addressed (M3's delivery indexes): to one or two sessions, sometimes a copy, sometimes no one's.
        if rng.random() < 0.8:
            f["to"] = [{"session": x} for x in rng.sample(SIDS, rng.choice([1, 1, 2]))]
            if rng.random() < 0.1:
                f["copy"] = True
            if rng.random() < 0.1:
                f["to"].append({"session": rng.choice(SIDS), "instance": "another-installation"})
        f["text"] = "hi"
    if rng.random() < 0.4 and kind != "joined":
        f["thread"] = rng.choice(THREADS)
    return store.event(writer, kind, sid, back, rewind, **f)


def lineage_event(store, rng, writer, sid, back=False, rewind=False):
    """An event for the lineage fuzz: membership most often, a `continued` retirement naming one of two
    successors (often a session the fuzz also writes, so chains form)."""
    r = rng.random()
    if r < 0.35:
        return store.event(writer, "retired", sid, back, rewind, reason="continued",
                           to=rng.choice(SIDS[:2] + ["not-a-session"] * (rng.random() < 0.1)))
    if r < 0.45:
        return store.event(writer, "retired", sid, back, rewind, reason=rng.choice(["ended", "moved", "replaced"]))
    if r < 0.8:
        f = {"alias": "a", "machine": "testhost", "cwd": "/w"}
        if rng.random() < 0.5:
            f["origin"] = {"kind": rng.choice(["spawn", "terminal"])}
        if rng.random() < 0.5:
            f["thread"] = rng.choice(THREADS)
        return store.event(writer, "joined", sid, back, rewind, **f)
    return random_event(store, rng, writer, sid, back, rewind)


class RowsFromCursors(unittest.TestCase):

    def check(self, store, noted=()):
        mine = store.mine(noted)
        truth = store.truth()
        self.assertEqual(set(mine), set(truth))
        for sid in truth:
            self.assertEqual(mine[sid], truth[sid], sid)
        self.assertEqual(real_order(mine), real_order(truth))
        index = {}
        for x, r in truth.items():
            for ep in r["episodes"]:
                if ep[1]:
                    index.setdefault(ep[1], {})[x] = max(index.setdefault(ep[1], {}).get(x, ""), ep[0])
        self.assertEqual(mine.thread_index, index)
        self.check_delivery(store)

    def check_delivery(self, store):
        """M3: what the duties and a delivery read from the indexes equals what they read of the whole log:
        _memberships, and each session's owed events past a settled prefix (sminos._owed of addressees)."""
        sminos._LOG_FILES.clear()
        sminos._MERGED.clear()
        whole = sminos._store_whole(store.project, "log")[1]
        self.assertEqual(store.logs.memberships(store.project.home), sminos._memberships(whole))
        # M7: the lineage index a reconciliation's publish_owners and lineage_of read (sminos._lineage_index),
        # from the member layer, equal to _lineage_scan of the merged log.
        self.assertEqual(store.logs.lineage(store.project.home), sminos._lineage_scan(whole))
        to = sminos._addressees(whole)
        d = store.logs.delivery(store.project.home)
        self.assertEqual(set(d.recipients()), set(to))
        rng = random.Random(len(whole))
        for sid in SIDS:
            record = {w: {"settled": rng.choice([0, 0, rng.randint(0, 40)]), "pending": None, "attempts": 0}
                      for w in {e["writer"] for e in whole}}
            want = sminos._owed(to.get(sid, []), sid, record)
            got = sminos._owed(store.logs.delivery(store.project.home, sid).owed(sid, record) or [], sid, record)
            self.assertEqual([(e["writer"], e["seq"]) for e in got], [(e["writer"], e["seq"]) for e in want], sid)
            self.assertEqual(got, want)

    def test_fuzz(self):
        """Random changes of every kind, each followed by a comparison with today's whole-log projection."""
        self.fuzz(random_event, int(os.environ.get("MEMBERS_FUZZ_SEEDS", "40")))

    def test_lineage_fuzz(self):
        """M7: the same changes over histories dense in what the lineage index reads — `continued`
        retirements, several sessions naming one successor, rejoins after them (which reset a row's `to`, not
        the index), publishing joins, a writer's clock gone back — so the latest retirement naming a session is
        decided by the log's merge order and not by the order folded."""
        self.fuzz(lineage_event, int(os.environ.get("MEMBERS_FUZZ_SEEDS", "40")))

    def fuzz(self, random_event, seeds):
        for seed in range(seeds):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                patch = mock.patch.object(M, "KEPT_LOOSE", rng.choice((1, 3, 64)))   # packs of every length
                patch.start()
                self.addCleanup(patch.stop)
                store = Store(self, rng)
                writers = {sid: ["testhost/" + sid] for sid in SIDS}
                for sid in SIDS[:3]:
                    writers[sid].append("testhost/%s~%016x" % (sid, rng.getrandbits(64)))
                    writers[sid].append("oldname/" + sid)
                ops = ["append"] * 8 + ["late", "other", "torn", "shrink", "replace", "inplace", "gone", "import",
                                        "rewind", "regrow"]
                for step in range(int(os.environ.get("MEMBERS_FUZZ_STEPS", "60"))):
                    op = rng.choice(ops)
                    sid = rng.choice(SIDS)
                    writer = rng.choice(writers[sid])
                    path = store.path(writer)
                    noted = (path,) if rng.random() < 0.7 else ()
                    if op == "append":
                        store.write(writer, [random_event(store, rng, writer, sid) for _ in range(rng.randint(1, 4))])
                    elif op == "rewind":
                        # A writer's clock goes back: `say`s and lifecycle events behind its own earlier ones.
                        store.write(writer, [random_event(store, rng, writer, sid, rewind=rng.random() < 0.7)
                                             for _ in range(rng.randint(1, 4))])
                    elif op == "regrow" and os.path.exists(path):
                        # Removed and written again before anyone read it (the fact said so; its inode may be reused).
                        with open(path, "rb") as f:
                            lines = [x for x in f.read().split(b"\n") if x]
                        os.unlink(path)
                        store.logs.note(path, "gone")
                        with open(path, "wb") as f:
                            f.write(b"".join(x + b"\n" for x in reversed(lines)))
                        store.write(writer, [random_event(store, rng, writer, sid)])
                    elif op == "late":
                        # Another writer's events with an earlier ts (a release that waited for its head, an import).
                        store.write(writer, [random_event(store, rng, writer, sid, back=True)])
                    elif op == "other":
                        human = "testhost/human"
                        path = store.path(human)
                        noted = (path,) if noted else ()
                        store.write(human, [random_event(store, rng, human, sid, back=rng.random() < 0.5)])
                    elif op == "torn":
                        e = random_event(store, rng, writer, sid)
                        line = json.dumps(e).encode()
                        cut = rng.choice([len(line), len(line) // 2])
                        store.write(writer, [], line[:cut])
                        self.check(store, noted)
                        with open(path, "ab") as f:
                            f.write(line[cut:] + b"\n")
                    elif op == "shrink" and os.path.exists(path):
                        with open(path, "rb") as f:
                            lines = f.read().split(b"\n")
                        with open(path, "r+b") as f:
                            f.truncate(len(b"\n".join(lines[:max(0, len(lines) // 2)])))
                    elif op == "replace" and os.path.exists(path):
                        with open(path, "rb") as f:
                            lines = [x for x in f.read().split(b"\n") if x]
                        rng.shuffle(lines)
                        tmp = path + ".tmp"
                        with open(tmp, "wb") as f:
                            f.write(b"".join(x + b"\n" for x in lines[:rng.randint(0, len(lines))]))
                        os.replace(tmp, path)
                    elif op == "inplace" and os.path.exists(path):
                        with open(path, "r+b") as f:
                            data = f.read()
                            i = data.find(b'"text": "x"')
                            if i >= 0:
                                f.seek(i)
                                f.write(b'"text": "y"')
                        # A coarse clock (Linux's timestamps move by the tick) can leave the key as it was: a
                        # rewrite within it is T4's racy key, which the coverage pass reads again; moved here.
                        st = os.stat(path)
                        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1000))
                    elif op == "gone" and os.path.exists(path):
                        os.unlink(path)
                    elif op == "import":
                        remote = "remote/" + rng.choice(SIDS)
                        path = store.path(remote)
                        noted = (path,) if noted else ()
                        store.write(remote, [random_event(store, rng, remote, remote.split("/")[1], back=True)
                                             for _ in range(rng.randint(1, 3))])
                    self.check(store, noted)

    def test_appends_read_only_what_was_appended(self):
        """A long history, then one appended event: the bytes read are that event's, and no session refolds."""
        store = Store(self, random.Random(1))
        sid = SIDS[0]
        w = "testhost/" + sid
        store.write(w, [store.event(w, "joined", sid, alias="ann", machine="testhost")] +
                    [store.event(w, "state", sid, state="busy") for _ in range(3000)])
        self.check(store)
        before = dict(store.logs.stats)
        line = store.write(w, [store.event(w, "state", sid, state="idle")])
        self.check(store, (line,))
        read = store.logs.stats["bytes"] - before["bytes"]
        self.assertLess(read, 300 + M.HEAD + M.GUARD, "the append, and the cursor's two guards")
        self.assertEqual(store.logs.stats["refolds"], before["refolds"])
        self.assertEqual(store.logs.stats["resets"], before["resets"])

    def test_late_import_refolds_its_session_alone(self):
        """An event of another writer with an earlier ts folds its session again, and no other."""
        store = Store(self, random.Random(2))
        for sid in SIDS:
            w = "testhost/" + sid
            store.write(w, [store.event(w, "joined", sid, alias=sid[:3], machine="testhost")])
        self.check(store)
        before = store.logs.stats["refolds"]
        h = "testhost/human"
        line = store.write(h, [store.event(h, "in-charge", SIDS[2], back=True, source="set", text="z")])
        self.check(store, (line,))
        # Each late event (below its session's last ts) folds that one session again: two refolds, of six sessions.
        w = "testhost/" + SIDS[3]
        store.clock[w] = 5000
        store.write(w, [store.event(w, "state", SIDS[3], state="idle")])
        self.check(store)
        line = store.write(h, [store.event(h, "status", SIDS[3], back=True, text="old")])
        self.check(store, (line,))
        self.assertEqual(store.logs.stats["refolds"] - before, 2)

    def test_the_events_kept_for_a_refold_are_packed(self):
        """A file read whole keeps no parsed event of its own for a refold, one appended to at most KEPT_LOOSE,
        and what it keeps reads back as it was written, in order."""
        store = Store(self, random.Random(3))
        w = "testhost/" + SIDS[0]
        written = [store.event(w, "state", SIDS[0], state="idle", text="t%d" % i) for i in range(200)]
        path = store.write(w, written[:50])
        self.check(store)
        kept = store.logs.projects[os.path.abspath(store.project.home)].cursors[path].by_sid[SIDS[0]]
        self.assertEqual((kept.loose, len(kept.packed)), ([], 1))
        for e in written[50:]:
            store.write(w, [e])
            store.mine((path,))
            self.assertLess(len(kept.loose), M.KEPT_LOOSE)
        self.assertEqual([e for _, e in kept], written)
        self.check(store)

    def test_a_sync_in_steps_is_whole_between_any_two(self):
        """sync_steps, stopped after any step (a child of sminos_executor forked there): the rows are those of the
        files read so far, and a sync begun then reads the rest, equal to the whole log."""
        for stop in range(1, 7):
            store = Store(self, random.Random(stop))
            for round_ in range(2):   # the baseline, then what was appended to files read before
                for sid in SIDS:
                    w = "testhost/" + sid
                    store.write(w, [random_event(store, store.rng, w, sid) for _ in range(4)])
                steps = store.logs.sync_steps(store.project.home, 1)
                for _ in range(stop):
                    if next(steps, self) is self:
                        break
                self.check(store)

    def test_a_file_nothing_moved_in_is_not_opened(self):
        """A sync stats a file it read before; a mode's change alone, which leaves the size and the mtime, opens it."""
        store = Store(self, random.Random(11))
        w = "testhost/" + SIDS[0]
        path = store.write(w, [store.event(w, "joined", SIDS[0], alias="ann", machine="testhost")])
        self.check(store)
        opened, real = [], open

        def spy(p, *a, **k):
            opened.append(p)
            return real(p, *a, **k)
        with mock.patch.object(M, "open", spy, create=True):
            self.assertTrue(store.logs.sync(store.project))
            self.assertEqual(opened, [])
            os.chmod(path, 0o640)
            self.assertTrue(store.logs.sync(store.project))
            self.assertEqual(opened, [path])
            self.assertTrue(store.logs.sync(store.project))
            self.assertEqual(opened, [path])
            if os.geteuid() != 0:
                os.chmod(path, 0)
                try:
                    self.assertFalse(store.logs.sync(store.project), "there and unreadable: no whole read")
                finally:
                    os.chmod(path, 0o600)
                self.assertTrue(store.logs.sync(store.project))
        self.check(store)

    def test_unreadable_file_keeps_what_it_held(self):
        """A writer file that cannot be read is no evidence its events are gone (E2)."""
        if os.geteuid() == 0:
            self.skipTest("root reads every file")
        store = Store(self, random.Random(3))
        sid = SIDS[0]
        w = "testhost/" + sid
        path = store.write(w, [store.event(w, "joined", sid, alias="ann", machine="testhost")])
        self.check(store)
        os.chmod(path, 0)
        try:
            info = store.mine((path,))
            self.assertEqual(info[sid]["latest"]["kind"], "joined")
        finally:
            os.chmod(path, 0o600)


class ReviewedTest(unittest.TestCase):
    """The branch review's cases (high, round 1), each failing on the code before its fix."""

    def store(self):
        return Store(self, random.Random(9))

    def test_a_writer_whose_clock_went_back_keeps_the_whole_logs_order(self):
        """One stream holds a `say` at 03 then the session's `joined` at 01 (seq order); another of its writers
        holds its `retired` at 02. The whole log's merge takes the retirement first and leaves it joined."""
        st = self.store()
        sid = SIDS[0]
        a, b = "testhost/" + sid, "testhost/%s~%016x" % (sid, 7)
        st.write(a, [{"ts": "2026-12-13T10:00:03.000Z", "writer": a, "seq": 1, "kind": "say", "session": sid},
                     {"ts": "2026-12-13T10:00:01.000Z", "writer": a, "seq": 2, "kind": "joined", "session": sid,
                      "alias": "ann"}])
        st.write(b, [{"ts": "2026-12-13T10:00:02.000Z", "writer": b, "seq": 1, "kind": "retired", "session": sid,
                      "reason": "ended"}])
        mine, truth = st.mine(), st.truth()
        self.assertEqual(truth[sid]["latest"]["kind"], "joined")
        self.assertEqual(mine[sid], truth[sid])

    def test_a_read_that_failed_is_tried_again_without_another_write(self):
        if os.geteuid() == 0:
            self.skipTest("root reads every file")
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        path = st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        st.mine((path,))
        st.write(w, [st.event(w, "retired", sid, reason="ended")])
        os.chmod(path, 0)
        try:
            self.assertEqual(st.mine((path,))[sid]["latest"]["kind"], "joined", "what it held stands")
        finally:
            os.chmod(path, 0o600)
        st.logs.drain()   # no new note
        self.assertEqual(st.logs.info(st.project.home)[sid]["latest"]["kind"], "retired")

    def test_a_say_read_by_a_recovered_read_tells_the_log_moved(self):
        """M3's review: a `say` moves no row, and a read that failed is tried again at the next drain with no fact
        behind it; the log-moved listener hears it then, so the loop's log turn delivers it."""
        if os.geteuid() == 0:
            self.skipTest("root reads every file")
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        path = st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        heard = []
        st.logs.subscribe_log(heard.append)
        st.mine((path,))
        self.assertEqual(heard, [st.project.home], "the baseline's read")
        st.write(w, [st.event(w, "say", sid, text="hi")])
        os.chmod(path, 0)
        try:
            st.logs.note(path)
            st.logs.drain()
            self.assertEqual(heard, [st.project.home], "a failed read moves nothing")
        finally:
            os.chmod(path, 0o600)
        st.logs.drain()   # no new note: the failed read tried again
        self.assertEqual(heard, [st.project.home] * 2, "the say, read by the recovered read, is heard")
        st.logs.drain()
        self.assertEqual(len(heard), 2, "nothing moved: nothing heard")

    def test_a_word_moves_the_row_and_tells_no_row_listener(self):
        """A session's own `state` or `titled` (a busy/idle flip's published word, the daemon's own write) moves its
        row and the generation, and no row listener: nothing a reconciliation reads moved (E3). A `renamed` does."""
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        path = st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        told, logged = [], []
        st.logs.subscribe(lambda home, sids: told.append(set(sids)))
        st.logs.subscribe_log(logged.append)
        st.mine((path,))
        self.assertEqual(told, [{sid}], "the baseline's rows")
        gen = st.logs.generation(st.project.home)
        st.write(w, [st.event(w, "state", sid, state="busy"), st.event(w, "titled", sid, title="t")])
        self.assertEqual(st.mine((path,))[sid]["state"]["state"], "busy")
        self.assertGreater(st.logs.generation(st.project.home), gen)
        self.assertEqual((told, len(logged)), ([{sid}], 2), "the log moved; no row listener told")
        st.write(w, [st.event(w, "renamed", sid, alias="bob")])
        st.mine((path,))
        self.assertEqual(told, [{sid}, {sid}], "a rename is told")
    def test_a_writer_split_over_two_files_is_owed_in_its_seq_order(self):
        """Round 2: seq 1 and 2 of one writer in two files, 2's ts earlier: owed in seq order, as log_read gives
        them, so a settled 2 never buries a failed 1."""
        st = self.store()
        to, w = SIDS[1], "testhost/" + SIDS[0]
        say = lambda seq, ts: {"ts": ts, "writer": w, "seq": seq, "kind": "say", "session": SIDS[0],
                               "to": [{"session": to}], "text": "m%d" % seq}
        st.write(w, [say(1, "2026-12-13T10:00:05.000Z")])
        st.write("testhost/" + SIDS[2], [say(2, "2026-12-13T10:00:01.000Z")])   # an import kept elsewhere
        st.logs.sync(st.project)
        got = st.logs.delivery(st.project.home, to).owed(to, {})
        self.assertEqual([e["seq"] for e in got], [1, 2])

    def test_an_installation_id_unreadable_at_the_read_excludes_nothing_for_good(self):
        st = self.store()
        to, w = SIDS[1], "testhost/" + SIDS[0]
        st.write(w, [{"ts": "2026-12-13T10:00:01.000Z", "writer": w, "seq": 1, "kind": "say", "session": SIDS[0],
                      "to": [{"session": to, "instance": "inst-1"}], "text": "bound"}])
        with mock.patch.object(sminos, "instance_id", side_effect=OSError("machine.json unreadable")):
            st.logs.sync(st.project)
            self.assertEqual(st.logs.delivery(st.project.home, to).owed(to, {}), [], "not owed while unreadable")
        with mock.patch.object(sminos, "instance_id", return_value="inst-1"):
            got = st.logs.delivery(st.project.home, to).owed(to, {})
        self.assertEqual([e["seq"] for e in got], [1], "owed once the id reads again, nothing read anew")

    def test_a_malformed_entry_is_passed_over_and_the_rest_read(self):
        st = self.store()
        to, w = SIDS[1], "testhost/" + SIDS[0]
        st.write(w, [{"ts": "2026-12-13T10:00:01.000Z", "writer": w, "seq": 2 ** 63, "kind": "say",
                      "session": SIDS[0], "to": [{"session": to}], "text": "too far"},
                     {"ts": "2026-12-13T10:00:02.000Z", "writer": w, "seq": 3, "kind": "say", "session": SIDS[0],
                      "to": [{"session": ["not", "a", "string"]}, {"session": to}], "text": "fine"}])
        st.logs.sync(st.project)   # no exception: the baseline reads on
        got = st.logs.delivery(st.project.home, to).owed(to, {})
        self.assertEqual([e["text"] for e in got], ["fine"])

    def test_a_file_removed_and_written_again_is_read_whole(self):
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        path = st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        st.mine((path,))
        with open(path, "rb") as f:
            data = f.read()
        os.unlink(path)
        st.logs.note(path, "gone")
        with open(path, "wb") as f:
            f.write(data.replace(b'"ann"', b'"bob"'))
        st.write(w, [st.event(w, "state", sid, state="idle")])
        self.assertEqual(st.mine((path,))[sid]["joined"]["alias"], "bob")
        self.assertEqual(dict(st.logs.info(st.project.home)), st.truth())

    def test_a_first_line_rewritten_in_place_as_the_file_grew_is_read_whole(self):
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        path = st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")] +
                        [st.event(w, "state", sid, state="busy") for _ in range(3)])
        st.mine((path,))
        with open(path, "r+b") as f:
            data = f.read()
            f.seek(data.index(b'"ann"'))
            f.write(b'"bob"')
        st.write(w, [st.event(w, "state", sid, state="idle")])
        self.assertEqual(st.mine((path,))[sid]["joined"]["alias"], "bob")

    def test_an_unreadable_projects_root_keeps_the_baseline_owed(self):
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        real = os.listdir
        failed = []

        def listdir(path):
            if path == st.logs.projects_root and not failed:
                failed.append(path)
                raise PermissionError(13, "denied")
            return real(path)
        with mock.patch.object(os, "listdir", listdir):
            st.logs.drain()
            self.assertIn(st.logs.projects_root, st.logs.unread)
            st.logs.drain()
        self.assertEqual(st.logs.info(st.project.home)[sid]["latest"]["kind"], "joined")
        self.assertNotIn(st.logs.projects_root, st.logs.unread)

    def test_a_project_named_is_read_while_the_root_cannot_be_listed(self):
        st = self.store()
        sid = SIDS[0]
        w = "testhost/" + sid
        st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        real = os.listdir

        def listdir(path):
            if path == st.logs.projects_root:
                raise PermissionError(13, "denied")
            return real(path)
        with mock.patch.object(os, "listdir", listdir):
            st.logs.drain()
            st.logs.sync(st.project)
            self.assertEqual(st.logs.info(st.project.home)[sid]["latest"]["kind"], "joined")
            self.assertFalse(st.logs.synced, "the baseline stays owed")
        st.logs.drain()
        self.assertTrue(st.logs.synced)

    def test_a_channels_log_binds_no_one(self):
        """An older copy's `joined` in a channel's log: no member there (view_of's rule), and no binding."""
        st = self.store()
        sid = SIDS[0]
        chan = os.path.join(os.environ["SMINOS_HOME"], "projects", "0a0b0c0d-0e0f-8000-8000-000000000001", "log")
        os.makedirs(chan)
        w = "testhost/" + sid
        with open(os.path.join(chan, "testhost.%s.jsonl" % sid), "w") as f:
            f.write(json.dumps({"ts": "2026-12-13T10:00:01.000Z", "writer": w, "seq": 1, "kind": "joined",
                                "session": sid, "alias": "ann", "machine": "testhost"}) + "\n")
        st.write(w, [st.event(w, "joined", sid, alias="ann", machine="testhost")])
        members = M.Members(st.logs)
        b = members.bindings(sid, all_seats=[])
        self.assertEqual([x["project"] for x in b["current"]], ["p-1"])


def tearDownModule():
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
