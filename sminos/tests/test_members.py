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

    def ts(self, writer, back=False):
        """Each writer's clock never goes back (an older copy's, an import's alike); `back`, a writer that
        stays behind the others (a late import, a release of events said earlier): its own last, else a
        start behind every other writer's."""
        now = max(self.clock.values(), default=1000)
        if writer not in self.clock:
            self.clock[writer] = now - self.rng.randint(5, 400) if back else now
        t = self.clock[writer] + self.rng.randint(0, 3)
        if not back:
            t = max(t, now)
        self.clock[writer] = t
        return "2026-12-13T10:%02d:%02d.%03dZ" % (t // 6000 % 60, t // 100 % 60, t % 100 * 10)

    def event(self, writer, kind, sid, back=False, **f):
        self.seq[writer] = self.seq.get(writer, 0) + 1
        return {"ts": self.ts(writer, back), "writer": writer, "seq": self.seq[writer], "kind": kind,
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


def random_event(store, rng, writer, sid, back=False):
    kind = rng.choice(["joined", "joined", "retired", "renamed", "state", "titled", "in-charge", "status", "status",
                       "unlisted", "channels"])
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
    if rng.random() < 0.4 and kind != "joined":
        f["thread"] = rng.choice(THREADS)
    return store.event(writer, kind, sid, back, **f)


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

    def test_fuzz(self):
        """Random changes of every kind, each followed by a comparison with today's whole-log projection."""
        for seed in range(int(os.environ.get("MEMBERS_FUZZ_SEEDS", "40"))):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                store = Store(self, rng)
                writers = {sid: ["testhost/" + sid] for sid in SIDS}
                for sid in SIDS[:3]:
                    writers[sid].append("testhost/%s~%016x" % (sid, rng.getrandbits(64)))
                    writers[sid].append("oldname/" + sid)
                ops = ["append"] * 8 + ["late", "other", "torn", "shrink", "replace", "inplace", "gone", "import"]
                for step in range(int(os.environ.get("MEMBERS_FUZZ_STEPS", "60"))):
                    op = rng.choice(ops)
                    sid = rng.choice(SIDS)
                    writer = rng.choice(writers[sid])
                    path = store.path(writer)
                    noted = (path,) if rng.random() < 0.7 else ()
                    if op == "append":
                        store.write(writer, [random_event(store, rng, writer, sid) for _ in range(rng.randint(1, 4))])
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
        self.assertLess(read, 300)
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


if __name__ == "__main__":
    unittest.main()
