#!/usr/bin/env python3
"""migrate's reads of the seat records (`sminos.migrate_record_json`, M7 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md): main runs
migrate before most verbs, a served one too, and it parsed every seat record
each call. Its input is now kept by each file's stat key; its rules are
untouched.

- Equivalence: over a root of seat records (stamped and unstamped groups,
  duplicate aliases, a legacy codex record working under a dead pid, one that
  is no JSON), migrate leaves the same files whether its reads are kept or
  every record is parsed (old_record_json), on a first call, a second,
  and after records are rewritten, replaced and removed between calls.
- Cost: a second call over records that held still parses none of them; a
  record rewritten since is parsed again.
Hermetic: every test has its own SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_migrate_reads.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import sys
import tempfile
import time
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

DEAD = 999999   # a pid nothing holds


def old_record_json(path):
    """migrate's read of a seat record before M7, every call: the reference migrate_record_json is held to."""
    with open(path) as f:
        return json.load(f)


def sid(i):
    return "%08d-1111-4111-8111-%012d" % (i, i)


def records(n=12):
    """{session: record JSON} as sminos and older copies wrote them, every case migrate's rules decide."""
    out = {}
    for i in range(n):
        r = {"alias": "a%d" % (i % 5), "status": "idle", "updated": "2026-12-0%dT00:00:00Z" % (1 + i % 9)}
        if i % 3:
            r["group"] = "g%d" % (i % 2)
        if i % 4 == 0:
            r.update(engine="codex", status="working", pid=DEAD)
        out[sid(i)] = r
    return out


class MigrateReads(unittest.TestCase):

    def setUp(self):
        self.homes = []

    def root(self, recs, bad=True):
        home = tempfile.mkdtemp(dir=BASE)
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "home"))
        os.makedirs(os.path.join(home, "s"), mode=0o700)
        for s, r in recs.items():
            with open(os.path.join(home, "s", s + ".json"), "w") as f:
                json.dump(r, f)
        if bad:
            with open(os.path.join(home, "s", sid(90) + ".json"), "w") as f:
                f.write('{"alias": "torn", ')
            # A record behind a UTF-8 BOM, unstamped: migrate's text-mode read refuses it, and so must the kept one
            # (a read that took it would have meta_set rewrite the record whole).
            with open(os.path.join(home, "s", sid(91) + ".json"), "wb") as f:
                f.write(b"\xef\xbb\xbf" + json.dumps({"alias": "bom", "status": "idle"}).encode())
        old = time.time() - 30   # held still past the racy window: a read of it is kept
        for name in os.listdir(os.path.join(home, "s")):
            os.utime(os.path.join(home, "s", name), (old, old))
        return home

    def run_migrate(self, home, reread):
        env = {"HOME": os.path.join(home, "home"), "SMINOS_HOME": os.path.join(home, "s")}
        read = old_record_json if reread else sminos.migrate_record_json
        with mock.patch.dict(os.environ, env), mock.patch.object(sminos, "migrate_record_json", read):
            sminos.forget_caches()
            sminos.migrate(quiet=True)

    def state(self, home):
        out = {}
        d = os.path.join(home, "s")
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                with open(os.path.join(d, name)) as f:
                    out[name] = f.read()
        return out

    def change(self, home, step):
        d = os.path.join(home, "s")
        if step == 0:   # rewritten in place, another alias that clashes
            p = os.path.join(d, sid(1) + ".json")
            with open(p) as f:
                r = json.load(f)
            r["alias"] = "a2"
            r.pop("group", None)
            with open(p, "w") as f:
                json.dump(r, f)
        elif step == 1:   # replaced by rename: a codex record working again under a dead pid
            p = os.path.join(d, sid(5) + ".json")
            with open(p + ".tmp", "w") as f:
                json.dump({"alias": "z", "engine": "codex", "status": "working", "pid": DEAD}, f)
            os.replace(p + ".tmp", p)
        elif step == 2:   # removed, and a new one
            os.unlink(os.path.join(d, sid(7) + ".json"))
            with open(os.path.join(d, sid(40) + ".json"), "w") as f:
                json.dump({"alias": "a0", "status": "idle"}, f)
        elif step == 3:   # the torn one completed
            with open(os.path.join(d, sid(90) + ".json"), "w") as f:
                json.dump({"alias": "torn", "status": "idle"}, f)

    def later(self):
        """The clock past the racy window from now on (its ctime included, which no utime sets back): what was
        written before a read has held still, so the read is kept."""
        real_ns = time.time_ns
        p = mock.patch.object(sminos.time, "time_ns", lambda: real_ns() + 2 * sminos.REGISTRY_RACY_NS)
        p.start()
        self.addCleanup(p.stop)

    def parses(self, fn):
        """fn() run with migrate's parses counted: [the path of each record json.load parsed]."""
        parsed = []
        real = json.load
        with mock.patch.object(sminos.json, "load", lambda f, *a, **k: parsed.append(f.name) or real(f, *a, **k)):
            fn()
        return parsed

    def test_migration_leaves_the_same_files_with_its_reads_kept_or_not(self):
        recs = records()
        kept, whole = self.root(recs), self.root(recs)
        self.later()
        n = len(recs) + 2
        for step in range(5):
            self.run_migrate(kept, reread=False)
            self.run_migrate(whole, reread=True)
            self.assertEqual(self.state(kept), self.state(whole), "after call %d" % step)
            parsed = self.parses(lambda: self.run_migrate(kept, reread=False))   # again over what it kept
            self.assertLess(len(parsed), n - 2, "call %d again: kept reads were taken (%d parsed)" % (step, len(parsed)))
            self.run_migrate(whole, reread=True)
            self.assertEqual(self.state(kept), self.state(whole), "after call %d, again" % step)
            if step < 4:
                self.change(kept, step)
                self.change(whole, step)

    def test_records_that_held_still_are_not_parsed_again(self):
        home = self.root(records(30), bad=False)
        self.run_migrate(home, reread=False)
        self.later()   # what the first call wrote has held still past the racy window
        self.run_migrate(home, reread=False)   # every record read once more, now kept
        self.assertEqual(self.parses(lambda: self.run_migrate(home, reread=False)), [], "nothing moved: nothing parsed")
        target = os.path.join(home, "s", sid(3) + ".json")
        with open(target) as f:
            r = json.load(f)
        with open(target, "w") as f:
            json.dump({**r, "note": "moved"}, f)
        with mock.patch.dict(os.environ, {"HOME": os.path.join(home, "home"), "SMINOS_HOME": os.path.join(home, "s")}):
            got = []
            self.assertEqual(self.parses(lambda: got.append(sminos.migrate_record_json(target))), [target],
                             "the moved one parsed again")
            self.assertEqual(got[0].get("note"), "moved")
        self.assertEqual(self.parses(lambda: self.run_migrate(home, reread=False)), [], "and kept again")

    def test_a_read_begun_within_the_racy_window_is_not_kept(self):
        """A record rewritten in place at the same size within the clock's tick keeps its stat key: a read begun
        before it had held still REGISTRY_RACY_NS is never kept, so a later read sees the rewrite."""
        home = self.root(records(3), bad=False)
        target = os.path.join(home, "s", sid(1) + ".json")
        with mock.patch.dict(os.environ, {"HOME": os.path.join(home, "home"), "SMINOS_HOME": os.path.join(home, "s")}):
            st = os.stat(target)
            within = max(st.st_mtime_ns, st.st_ctime_ns) + sminos.REGISTRY_RACY_NS // 2
            # The read begins within the window and the clock crosses it while the read runs: only the time taken
            # before the open may decide.
            crossed = []
            real = json.load
            with mock.patch.object(sminos.time, "time_ns",
                                   lambda: within + (2 * sminos.REGISTRY_RACY_NS if crossed else 0)), \
                    mock.patch.object(sminos.json, "load", lambda f, *a, **k: crossed.append(1) or real(f, *a, **k)):
                first = sminos.migrate_record_json(target)
            self.assertNotIn(target, sminos._MIGRATE_READS, "begun within the window: not kept")
            with open(target) as f:
                body = f.read()
            changed = body.replace('"a1"', '"b1"')
            self.assertEqual(len(changed), len(body))
            with open(target, "r+") as f:   # same size, in place
                f.write(changed)
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))   # the coarse clock's tick: mtime unmoved
            self.assertEqual(first["alias"], "a1")
            self.assertEqual(sminos.migrate_record_json(target)["alias"], "b1", "read again, not kept")


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(BASE, True)
