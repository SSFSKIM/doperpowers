#!/usr/bin/env python3
"""What the daemon's loop and its uplink cost on a machine that follows every
project of its org (F1 of the org directory's acceptance run, 2026-10-19):
a member on another machine costs no look for a transcript here; a session
with none here (an old seat's) costs no walk of ~/.claude/projects per ask;
a reconciliation deciding on a resolution older than a move does not undo
the move (F3). Hermetic: HOME and SMINOS_HOME are temporary.
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import errno
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN_ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN_ROOT, "skills", "sminos", "scripts")
T = tempfile.mkdtemp(prefix="sms.", dir="/tmp")
HOME, SH = os.path.join(T, "home"), os.path.join(T, "s")
os.environ.update(HOME=HOME, SMINOS_HOME=SH, SMINOS_DERIVE_EVERY="0")
for k in ("CLAUDE_CODE_SESSION_ID", "SMNS_INTERNAL", "SMNS_MEMBER", "DAEMON_HOME", "DAEMON_HOST", "AGORA_HOME"):
    os.environ.pop(k, None)
PROJECTS = os.path.join(HOME, ".claude", "projects")
os.makedirs(os.path.join(HOME, ".claude", "sessions"))
os.makedirs(os.path.join(SH, "daemon"))
os.makedirs(os.path.join(T, "bin"))
with open(os.path.join(T, "bin", "claude"), "w") as f:
    f.write('#!/bin/sh\ncase "$1" in agents) echo "[]";; esac\nexit 0\n')
os.chmod(os.path.join(T, "bin", "claude"), 0o755)
os.environ["PATH"] = os.path.join(T, "bin") + os.pathsep + os.environ["PATH"]
ORG, MACHINE, OTHER = "org-1", "testhost", "mini"
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)

import sminos  # noqa: E402
from rl10_identity import write_identity  # noqa: E402

write_identity(SH, MACHINE, org=ORG)   # cut over: enrolled in ORG, its own project MACHINE's

daemon = sminos.daemon_module()
uplink = sminos.sibling_module("sminos_uplink")
import fed_link  # noqa: E402 — a Link on the projection (a standalone feed)
SLEEPERS = []
PROCS = {}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f)


def transcript(cwd, sid):
    path = os.path.join(PROJECTS, cwd.replace("/", "-").replace(".", "-"), sid + ".jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(json.dumps({"type": "user", "cwd": cwd, "sessionId": sid, "message": {"role": "user", "content": "hi"}})
                + "\n")


def checkout(name, pid=None):
    """A git checkout; with `pid`, its .smns names hub project `pid` (registered here)."""
    d = os.path.join(T, "r", name)
    os.makedirs(os.path.join(d, ".git"), exist_ok=True)
    if pid:
        write(os.path.join(d, ".smns"), {"project": pid, "name": name, "hub": {"org": ORG}})
        write(os.path.join(SH, "projects", pid, "project.json"),
              {"project": pid, "name": name, "remote": "", "root": d, "hub": {"url": "http://127.0.0.1:9", "org": ORG}})
    return d


def live_session(cwd, sid=None, with_transcript=True):
    """A session whose engine record names a running process (a `sleep`, kept in PROCS)."""
    sid = sid or str(uuid.uuid4())
    p = subprocess.Popen(["sleep", "600"])
    SLEEPERS.append(p)
    PROCS[sid] = p
    if with_transcript:
        transcript(cwd, sid)
    write(os.path.join(HOME, ".claude", "sessions", "%d.json" % p.pid),
          {"pid": p.pid, "sessionId": sid, "cwd": cwd, "kind": "interactive", "entrypoint": "cli",
           "name": "s-" + sid[:4], "nameSource": "derived", "status": "idle"})
    return sid


def remote_member(project, sid, i):
    w = "%s/%s" % (OTHER, sid)
    path = os.path.join(project.home, "log", w.replace("/", ".") + ".jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for seq, e in enumerate([
                {"kind": "joined", "alias": "m%d" % i, "name_source": "derived", "machine": OTHER,
                 "cwd": "/Users/mini/p%d" % i, "session_kind": "interactive"},
                {"kind": "state", "state": "idle", "machine": OTHER},
                {"kind": "titled", "title": "remote %d" % i}], 1):
            f.write(json.dumps({"ts": "2026-10-18T00:00:%02d.000Z" % i, "writer": w, "seq": seq, "session": sid, **e})
                    + "\n")


def settle():
    """Past TRANSCRIPT_SHARED: a `fresh` ask after this lists the directories again."""
    time.sleep(sminos.TRANSCRIPT_SHARED + 0.05)


def quietly(fn, *args, **kwargs):
    import io
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = io.StringIO(), io.StringIO()
    try:
        return fn(*args, **kwargs)
    finally:
        said, sys.stdout, sys.stderr = sys.stderr.getvalue(), out, err
        assert "tick failed" not in said, said


def refreshes():
    index = getattr(sminos, "_TINDEX", None)
    return index.refreshes if index is not None else 0


class Walks:
    """Every glob of ~/.claude/projects and every refresh of the transcript
    index while it is held, and every session a transcript was looked up for."""

    def __enter__(self):
        self.globs, self.asked = [], []
        self.refreshes = refreshes()
        self.real_glob, self.real_path = glob.glob, sminos.transcript_path

        def counted(pattern, *a, **k):
            if str(pattern).startswith(PROJECTS):
                self.globs.append(pattern)
            return self.real_glob(pattern, *a, **k)

        def asked(sid, *a, **k):
            self.asked.append(sid)
            return self.real_path(sid, *a, **k)

        glob.glob, sminos.transcript_path = counted, asked
        return self

    def __exit__(self, *_):
        glob.glob, sminos.transcript_path = self.real_glob, self.real_path
        self.refreshes = refreshes() - self.refreshes


class Scale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for i in range(300):   # other work's project directories
            transcript("/Users/someone/w%d" % i, str(uuid.uuid4()))
        pid = str(uuid.uuid4())
        cls.root = checkout("app", pid)
        cls.project = sminos.known_project(pid)
        cls.remote = [str(uuid.uuid4()) for _ in range(30)]
        for i, sid in enumerate(cls.remote):
            remote_member(cls.project, sid, i)
        # Old seats of this machine whose transcripts the engine cleaned up.
        cls.old = []
        for i in range(30):
            sid = str(uuid.uuid4())
            cls.old.append(sid)
            write(os.path.join(SH, "%s.json" % uuid.uuid4()),
                  {"alias": "old%d" % i, "group": "fleet", "current": sid, "cwd": cls.root, "status": "idle"})
        cls.live = live_session(cls.root)
        quietly(daemon.tick_all)   # joins the seats and the live session

    def test_a_remote_member_costs_no_transcript_look(self):
        with Walks() as w:
            quietly(daemon.tick_all)
            sminos.forget_caches()
            view = sminos.view_of(self.project)   # what list shows, titles read
        self.assertEqual(len([m for m in view.members if not m.local]), len(self.remote))
        self.assertEqual(sorted(set(w.asked) & set(self.remote)), [])

    def test_sessions_without_a_transcript_cost_no_walk_each(self):
        with Walks() as w:
            for _ in range(3):
                quietly(daemon.tick_all)
                sminos.forget_caches()
                sminos.view_of(self.project)
        self.assertTrue(set(self.old) <= set(w.asked), "the old seats were asked about")
        self.assertEqual(w.globs, [], "no glob of the projects directory once the index is built")
        self.assertLessEqual(w.refreshes, 1, "the index is refreshed at most once a TRANSCRIPT_FRESH")

    def test_a_transcript_that_appears_is_found_by_a_poller(self):
        sid = str(uuid.uuid4())
        self.assertFalse(sminos.transcript_contains(sid, '"hi"'))
        transcript(self.root, sid)
        settle()
        self.assertTrue(sminos.transcript_contains(sid, '"hi"'))
        sid = str(uuid.uuid4())
        self.assertEqual(sminos.transcript_rows(sid), [])
        transcript(self.root, sid)
        settle()
        self.assertEqual(len(sminos.transcript_rows(sid)), 1, "a one-shot reader finds what appeared since")


class StaleResolution(unittest.TestCase):
    """F3: a tick whose resolution predates a .smns written under a live
    session reconciled the old project afresh and joined the session there
    again, after a reading verb had moved it."""

    def test_a_stale_resolution_does_not_rejoin_a_moved_session(self):
        d = checkout("stray")   # no .smns: this machine's own project
        sid = live_session(d)
        sminos.forget_caches()
        own = sminos.own_machine_project()
        quietly(daemon.tick_all)
        self.assertEqual(sminos.latest_membership(sminos._own_events(own, sid)), "joined")
        # The caches of a tick that began now: the session resolves to `own`.
        sminos.forget_caches()
        stale = sminos.view_of(own, titles=False)
        self.assertIn(sid, {m.session for m in stale.members})
        # A .smns lands, and another process (a reading verb) moves the session.
        pid = str(uuid.uuid4())
        checkout("stray", pid)
        new = sminos.known_project(pid)
        sminos.lifecycle(own, sid, "retired", by="", reason="moved", project=pid)
        sminos.lifecycle(new, sid, "joined", **sminos.joined_fields("s", "derived", d))
        # The tick goes on with what it resolved before.
        self.assertEqual(sminos.resolve_project(d).id, own.id, "the tick's resolution is the stale one")
        sminos.view_of(own, titles=False)
        self.assertEqual(sminos.latest_membership(sminos._own_events(own, sid)), "retired",
                         "the reconciliation did not join it to its old project again")


class FreshDecisions(unittest.TestCase):
    """What a reconciliation writes on a transcript's evidence looks for it as
    the directories are now, not as the index last listed them: a transcript
    may be seconds old (the review of the index)."""

    def test_a_hand_off_newer_than_the_index_is_not_retired_ended(self):
        d = checkout("handoff")
        own = sminos.own_machine_project()
        sid, job = live_session(d, with_transcript=False), str(uuid.uuid4())
        sminos.forget_caches()
        quietly(daemon.tick_all)   # joins it, and lists the transcripts before it has one
        self.assertEqual(sminos.latest_membership(sminos._own_events(own, sid)), "joined")
        path = os.path.join(PROJECTS, d.replace("/", "-").replace(".", "-"), sid + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:   # its first turn, then the harness sends it to the background
            f.write(json.dumps({"type": "user", "cwd": d, "sessionId": sid,
                                "message": {"role": "user", "content": "go"}}) + "\n")
            f.write(json.dumps({"type": "continued-in", "continuedInSessionId": job}) + "\n")
        PROCS[sid].kill()
        PROCS[sid].wait()
        settle()
        quietly(daemon.tick_all)   # within TRANSCRIPT_FRESH of the last listing
        last = next(e for e in reversed(sminos._own_events(own, sid)) if e["kind"] in sminos.MEMBERSHIP)
        self.assertEqual((last["kind"], last.get("reason"), last.get("to")), ("retired", "continued", job))

    def test_a_recheck_reads_a_transcript_newer_than_the_index(self):
        a, b = checkout("launched"), checkout("wandered", str(uuid.uuid4()))
        sid = str(uuid.uuid4())
        rec = {"pid": os.getpid(), "sessionId": sid, "cwd": b}   # the shell moved on; the launch was in `a`
        sminos.forget_caches()
        sminos.transcript_path(str(uuid.uuid4()))   # the generation's listing, before the transcript
        transcript(a, sid)
        settle()
        self.assertNotEqual(sminos.record_project(rec).id, sminos.resolve_project(a).id)
        self.assertEqual(sminos.record_project(rec, fresh=True).id, sminos.resolve_project(a).id)


class SharedRefresh(unittest.TestCase):
    def test_a_passs_fresh_asks_share_one_listing(self):
        """Many writes of one pass (every seat under a .smns that just landed)
        each ask `fresh`: one refresh serves them all for TRANSCRIPT_SHARED."""
        index, now = sminos._TINDEX, [1000.0]
        index.clock = lambda: now[0]
        try:
            sminos.transcripts_now()
            before = index.refreshes
            for _ in range(50):
                sminos.transcript_path(str(uuid.uuid4()), fresh=True)
            self.assertEqual(index.refreshes, before)
            now[0] += sminos.TRANSCRIPT_SHARED
            sminos.transcript_path(str(uuid.uuid4()), fresh=True)
            self.assertEqual(index.refreshes, before + 1)
            # What this process just caused (derive's fork) is found by a one-shot look.
            sid = str(uuid.uuid4())
            transcript(os.path.join(T, "r", "app"), sid)
            self.assertEqual(sminos.transcript_path(sid, fresh=True), "", "inside the shared window")
            self.assertTrue(sminos.transcript_now(sid).endswith(sid + ".jsonl"))
        finally:
            index.clock = time.monotonic
            sminos.transcripts_now()


class HotLooksOnRl10(unittest.TestCase):
    """The upload pass between scans (HubLog.writers with `live`): a machine's
    history is hundreds of own writers of sessions long ended, and the pass
    runs every UPLOAD_EVERY. It looks again only at the hot ones — a running
    session's, the operator's, one that changed lately, one it holds nothing
    of — and lists the log directory again only once it changed; the scan's
    whole look sees the rest (2026-10-28: an idle uplink at 5–16 % of a core)."""

    HOUR_AGO = time.time() - 3600

    def setUp(self):
        hublog = sminos.sibling_module("sminos_hublog")
        pid = str(uuid.uuid4())
        checkout("hot-%s" % pid[:8], pid)
        self.project = sminos.known_project(pid)
        self.log_dir = os.path.join(self.project.home, "log")
        os.makedirs(self.log_dir, exist_ok=True)
        self.sids = [str(uuid.uuid4()) for _ in range(40)]
        for sid in self.sids:
            self.write("%s/%s" % (MACHINE, sid), sid, 1)
        self.write(MACHINE + "/human", None, 1)
        self.write("%s/%s" % (OTHER, uuid.uuid4()), None, 1)   # another machine's: no upload's
        for name in os.listdir(self.log_dir):
            os.utime(os.path.join(self.log_dir, name), (self.HOUR_AGO, self.HOUR_AGO))
        self.still()
        self.hl = hublog.HubLog(self.project, {"machine": MACHINE})
        self.hl.writers(own=True)   # the whole look: every own writer read

    def write(self, writer, sid, seq):
        path = os.path.join(self.log_dir, writer.replace("/", ".") + ".jsonl")
        with open(path, "a") as f:
            f.write(json.dumps({"ts": "2026-10-28T00:00:%02d.000Z" % seq, "writer": writer, "seq": seq,
                                "kind": "say", "session": sid or "", "to": [], "text": "x"}) + "\n")
        return path

    def still(self):
        """The log directory as it is after an hour of no file made or removed."""
        os.utime(self.log_dir, (self.HOUR_AGO, self.HOUR_AGO))

    def looked(self, live):
        """(what a hot look returns, the own writer files it looked at, whether it listed the directory)."""
        real_stat, real_glob, real_listdir = os.stat, glob.glob, os.listdir
        stats, lists = [], []

        def stat(path, *a, **k):
            if str(path).startswith(self.log_dir + os.sep):
                stats.append(os.path.basename(path))
            return real_stat(path, *a, **k)

        def counted(pattern, *a, **k):
            lists.append(pattern)
            return real_glob(pattern, *a, **k)

        def listdir(path=".", *a, **k):
            if path == self.log_dir:
                lists.append(path)
            return real_listdir(path, *a, **k)
        with mock.patch.object(os, "stat", stat), mock.patch.object(glob, "glob", counted), \
                mock.patch.object(os, "listdir", listdir):
            got = self.hl.writers(own=True, live=live)
        return got, sorted(stats), bool(lists)

    def unlistable(self):
        """The log directory's listing failing as it does in a process out of
        descriptors (many threads and sockets), its stat still answering."""
        def failing(real):
            def call(path=".", *a, **k):
                if path == self.log_dir:
                    raise OSError(errno.EMFILE, os.strerror(errno.EMFILE), path)
                return real(path, *a, **k)
            return call
        return mock.patch.multiple(os, scandir=failing(os.scandir), listdir=failing(os.listdir))

    def name(self, sid):
        return "%s.%s.jsonl" % (MACHINE, sid)

    def test_a_hot_look_passes_the_quiet_history_by(self):
        running = self.sids[0]
        recent = self.write("%s/%s" % (MACHINE, self.sids[1]), self.sids[1], 2)   # changed a moment ago
        self.hl.writers(own=True)
        got, stats, listed = self.looked({running})
        self.assertEqual(stats, sorted([self.name(running), os.path.basename(recent), MACHINE + ".human.jsonl"]))
        self.assertFalse(listed, "an unchanged directory is not listed again")
        self.assertEqual(len(got), len(self.sids) + 1, "every own writer is still in what it returns")
        self.assertEqual(got["%s/%s" % (MACHINE, self.sids[1])][0], 2)

    def test_what_a_hot_look_passes_by_the_whole_look_sees(self):
        quiet, running = self.sids[2], self.sids[3]
        self.write("%s/%s" % (MACHINE, quiet), quiet, 2)
        self.write("%s/%s" % (MACHINE, running), running, 2)
        self.still()
        got, _, _ = self.looked({running})
        self.assertEqual(got["%s/%s" % (MACHINE, running)][0], 2, "a running session's append: the next pass")
        self.assertEqual(got["%s/%s" % (MACHINE, quiet)][0], 1, "a writer quiet for an hour waits for the scan")
        self.assertEqual(self.hl.writers(own=True)["%s/%s" % (MACHINE, quiet)][0], 2, "the scan's whole look")

    def test_a_session_that_stopped_stays_hot_for_its_last_events(self):
        sid = self.sids[4]
        self.looked({sid})
        self.write("%s/%s" % (MACHINE, sid), sid, 2)   # the daemon's `retired`, after the process ended
        self.still()
        got, _, _ = self.looked(set())
        self.assertEqual(got["%s/%s" % (MACHINE, sid)][0], 2)

    def test_a_new_writer_is_listed_and_read(self):
        sid = str(uuid.uuid4())
        self.write("%s/%s" % (MACHINE, sid), sid, 1)
        got, stats, listed = self.looked(set())
        self.assertTrue(listed, "a file made there moves the directory's mtime")
        self.assertIn(self.name(sid), stats)
        self.assertEqual(got["%s/%s" % (MACHINE, sid)][0], 1)

    def test_a_look_that_lists_again_is_whole(self):
        """A file replaced by rename moves the directory, not the quiet
        writer's hotness: the look that lists again looks at every file."""
        quiet = self.sids[5]
        path = os.path.join(self.log_dir, self.name(quiet))
        with open(path) as f:
            first = f.read()
        with open(path + ".tmp", "w") as f:
            f.write(first + json.dumps({"ts": "2026-10-28T00:00:02.000Z", "writer": "%s/%s" % (MACHINE, quiet),
                                        "seq": 2, "kind": "say", "session": quiet, "to": [], "text": "x"}) + "\n")
        os.utime(path + ".tmp", (self.HOUR_AGO, self.HOUR_AGO))
        os.replace(path + ".tmp", path)
        got, _, listed = self.looked(set())
        self.assertTrue(listed)
        self.assertEqual(got["%s/%s" % (MACHINE, quiet)][0], 2)

    def test_a_listing_taken_as_the_directory_changed_is_not_kept(self):
        """On a coarse clock a file made in the tick of the listing leaves
        the directory's mtime as the listing saw it: a listing is kept only
        once the directory held still RACY before it."""
        now = time.time()
        os.utime(self.log_dir, (now, now))
        self.looked(set())
        sid = str(uuid.uuid4())
        self.write("%s/%s" % (MACHINE, sid), sid, 1)
        os.utime(self.log_dir, (now, now))   # the same mtime: made within the same tick
        got, _, listed = self.looked(set())
        self.assertTrue(listed)
        self.assertIn("%s/%s" % (MACHINE, sid), got)

    def test_a_listing_that_failed_is_not_kept(self):
        """A directory that could not be listed is no empty directory: the
        look keeps nothing of it, and the next one lists it again, though
        the directory held still and nothing in it changed since."""
        sid = str(uuid.uuid4())
        self.write("%s/%s" % (MACHINE, sid), sid, 1)
        os.utime(self.log_dir, (self.HOUR_AGO - 60, self.HOUR_AGO - 60))   # moved since setUp's listing, and still
        with self.unlistable():
            self.hl.writers(own=True, live=set())
        got, _, listed = self.looked(set())
        self.assertTrue(listed, "listed again")
        self.assertEqual(len(got), len(self.sids) + 2, "every own writer, the new one too")
        self.assertIn("%s/%s" % (MACHINE, sid), got)

    def test_the_own_files_are_those_glob_matches(self):
        """The listing matches as glob matched `<prefix>*.jsonl`: the prefix
        taken literally, a hidden name only for a hidden prefix."""
        hublog = sminos.sibling_module("sminos_hublog")
        for machine in ("testhost", "we[ir]d*?", ".dot", "org/host"):
            home = tempfile.mkdtemp(dir=T)
            d = os.path.join(home, "log")
            os.mkdir(d)
            prefix = machine.replace("/", ".") + "."
            for name in (prefix + "a.jsonl", prefix + ".jsonl", prefix + "jsonl", prefix + "a.jsonl.tmp",
                         "." + prefix + "a.jsonl", "x" + prefix + "a.jsonl", "legacy.a.jsonl", ".legacy.a.jsonl",
                         prefix.upper() + "a.jsonl", prefix + "a\nb.jsonl"):
                open(os.path.join(d, name), "w").close()
            hl = hublog.HubLog(types.SimpleNamespace(home=home), {"machine": machine})
            for archive in (False, True):
                hl.archive, hl.listing = archive, None
                want = [p for prefix_ in [prefix] + (["legacy."] if archive else [])
                        for p in glob.glob(os.path.join(glob.escape(d), glob.escape(prefix_) + "*.jsonl"))]
                self.assertEqual(sorted(hl.own_paths()[0]), sorted(want), (machine, archive))


class QuietReads(unittest.TestCase):
    """The projection computes a project's rows (its members, as the uplink
    publishes them) again only once what they draw on moved: its log, its
    members' engine records; every project at a whole pass (the backstop).
    The rows of a standalone feed, as the uplink's own projection keeps them
    (sminos_feed.Local, Producer._project)."""

    def setUp(self):
        pid = str(uuid.uuid4())
        self.root = checkout("quiet-%s" % pid[:8], pid)
        self.project = sminos.known_project(pid)
        self.sid = live_session(self.root)
        quietly(daemon.tick_all)   # joins it
        self.feed = fed_link.feed()
        self.addCleanup(self.feed.close)
        self.local = self.feed.source
        self.reads()
        self.assertIn(self.sid, (self.feed.rows.get(pid) or {}).get("members", {}), "the first read: its live member")

    def reads(self, whole=False):
        """The projects whose rows the feed's next step computes, once what was written is noted (`whole`: the
        backstop's pass)."""
        fed_link.caught_up(self.feed)
        computed = []
        real = self.local.producer._project
        with mock.patch.object(self.local.producer, "_project",
                               side_effect=lambda pid: computed.append(pid) or real(pid)):
            if whole:
                self.local.backstop()
            else:
                self.local.step()
        self.feed.take()
        return computed.count(self.project.id)

    def test_an_unmoved_project_is_not_read_again(self):
        self.assertEqual(self.reads(), 0)
        self.assertEqual(self.reads(), 0)

    def test_an_append_to_its_log_is_read(self):
        self.assertEqual(self.reads(), 0)
        sminos.log_append(self.project, "%s/%s" % (OTHER, uuid.uuid4()), "say", to=[], text="hi")
        self.assertEqual(self.reads(), 1)
        self.assertEqual(self.reads(), 0)

    def test_a_members_engine_record_is_read(self):
        """Its state word comes from there, not the log."""
        self.assertEqual(self.reads(), 0)
        path = next(os.path.join(HOME, ".claude", "sessions", n) for n in os.listdir(os.path.join(HOME, ".claude", "sessions"))
                    if json.load(open(os.path.join(HOME, ".claude", "sessions", n))).get("sessionId") == self.sid)
        rec = json.load(open(path))
        rec["status"] = "busy"
        write(path, rec)
        self.assertEqual(self.reads(), 1)

    def test_every_project_is_read_at_the_backstop(self):
        self.assertEqual(self.reads(), 0)
        self.assertEqual(self.reads(whole=True), 1)


class FileOps:
    """Every file operation this process makes while it is held, by kind
    (the audit hook's events): `writes` are opens for writing, renames,
    removals, directories made, chmods and truncations; `locks` the opens
    for appending of a `*.lock` (flocked's, which write nothing); `opens`
    every other open, by path. /dev/null (a child's stdin) is none."""

    WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    on = None

    @classmethod
    def hook(cls, event, args):
        held = cls.on
        if held is None:
            return
        if event == "open" and not isinstance(args[0], int):
            path, mode, flags = args
            written = any(c in mode for c in "wax+") if isinstance(mode, str) else bool(flags & cls.WRITE_FLAGS)
            if str(path) == os.devnull:
                return
            if written and mode == "a" and str(path).endswith(".lock"):
                held.locks.append(str(path))
            else:
                (held.writes if written else held.opens).append(str(path))
        elif event in ("os.rename", "os.remove", "os.mkdir", "os.chmod", "os.truncate"):
            held.writes.append("%s %s" % (event, args[0]))
        elif event == "os.utime":
            held.utimes.append(str(args[0]))

    def __enter__(self):
        self.writes, self.opens, self.locks, self.utimes = [], [], [], []
        FileOps.on = self
        return self

    def __exit__(self, *_):
        FileOps.on = None


sys.addaudithook(FileOps.hook)


class QuietTick(unittest.TestCase):
    """A tick of a machine where nothing moved writes nothing, and opens
    nothing of its history: what it reads again is what a stat shows
    unchanged (each project's record, the registrations, the session
    records, the delivery records, the policy, the .smns and git files), so
    only the engine's records of the running sessions are opened; the
    tick's end is one utime of daemon/ticked. Between ticks the loop's polls
    (the nudge, hub.json, the endpoint's rl10.json) make nothing and open
    nothing unchanged. Measured on the MacBook's state on 2026-10-28, a
    quiet tick did 84 renames of project records changed only in their
    stamp, 193 failed mkdirs and 1100 opens."""

    maxDiff = None  # a failure prints the whole write list

    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"SMINOS_DERIVE_EVERY": "300"})
        cls.env.start()
        # A derivation started a minute ago, by a process long gone: none is due.
        write(os.path.join(SH, "daemon", "state.json"),
              {"derive": {"pid": 999999, "start": "", "started": time.time() - 60}})
        write(os.path.join(SH, "daemon", "policy.json"), {"read_only": False})
        write(os.path.join(HOME, ".claude", "settings.json"), {"permissions": {"defaultMode": "default"}})
        cls.projects = []
        for k in range(3):
            pid = str(uuid.uuid4())
            root = checkout("quiet-tick-%d" % k, pid)
            project = sminos.known_project(pid)
            cls.projects.append(project)
            for i in range(10):
                remote_member(project, str(uuid.uuid4()), i)
            # This machine's history there: sessions that joined and ended, one
            # owed a say from the other machine after it closed.
            for i in range(20):
                sid = str(uuid.uuid4())
                w = "%s/%s" % (MACHINE, sid)
                path = os.path.join(project.home, "log", w.replace("/", ".") + ".jsonl")
                with open(path, "w") as f:
                    for seq, e in enumerate([
                            {"kind": "joined", "alias": "past%d" % i, "name_source": "derived", "machine": MACHINE,
                             "cwd": root, "session_kind": "interactive"},
                            {"kind": "retired", "by": "", "reason": "ended"}], 1):
                        f.write(json.dumps({"ts": "2026-10-18T01:00:%02d.000Z" % i, "writer": w, "seq": seq,
                                            "session": sid, **e}) + "\n")
                if i == 0:
                    sminos.log_append(project, "%s/%s" % (OTHER, uuid.uuid4()), "say",
                                      to=[{"session": sid, "alias": "past0"}], text="for a closed session")
            live_session(root)
        # The live sessions' transcripts listed now: a tick reads the index as last listed, and a listing that
        # some later tick's fresh look takes would show them to the tick after it, which writes their launch
        # directories then (a stopped thread with no transcript asks fresh at every tick).
        sminos.transcripts_now()
        for _ in range(3):   # joins the live sessions, publishes their words, reports what the closed sessions are owed
            quietly(daemon.tick_all, quiet=True)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_a_quiet_tick_writes_nothing(self):
        with FileOps() as ops:
            quietly(daemon.tick_all, quiet=True)
        self.assertEqual(ops.writes, [])
        self.assertEqual(ops.utimes, [os.path.join(SH, "daemon", daemon.TICKED)], "the tick's end, marked")
        self.assertEqual([p for p in ops.locks if not p.endswith(os.sep + ".sync-op.lock")], [],
                         "no lock is taken but a git mirror's, whose fetch is the tick's")
        engine = os.path.join(HOME, ".claude", "sessions") + os.sep
        running = len(os.listdir(engine))
        # On Linux a running session's process start is read off /proc (macOS asks sysctl).
        procs = [p for p in ops.opens if p.startswith(sminos.PROC + os.sep)]
        self.assertEqual([p for p in ops.opens if not p.startswith(engine) and p not in procs], [],
                         "nothing but the engine's records of the running sessions, and their processes, is opened")
        self.assertLessEqual(len(ops.opens) - len(procs), running)
        self.assertLessEqual(len(procs), running + 1, "one look at each running session's process, and the boot time")

    def test_a_quiet_tick_leaves_every_record_as_it_was(self):
        quietly(daemon.tick_all, quiet=True)
        records = {p.id: open(os.path.join(p.home, "daemon.json")).read() for p in self.projects}
        quietly(daemon.tick_all, quiet=True)
        self.assertEqual({p.id: open(os.path.join(p.home, "daemon.json")).read() for p in self.projects}, records)

    def test_a_change_is_still_seen(self):
        """What a quiet tick skips is only what did not move: a say to the
        closed session is reported, so its record moves, and the tick after
        is quiet again."""
        project = self.projects[1]
        closed = next(e["session"] for e in sminos.log_read(project)
                      if e["kind"] == "retired" and e["writer"].startswith(MACHINE + "/"))
        path = os.path.join(project.home, "recorded", closed + ".json")
        before = json.load(open(path)) if os.path.exists(path) else {}
        sminos.log_append(project, "%s/%s" % (OTHER, uuid.uuid4()), "say",
                          to=[{"session": closed, "alias": "x"}], text="later")
        quietly(daemon.tick_all, quiet=True)
        self.assertEqual(len(json.load(open(path))), len(before) + 1, "the new say is reported for the closed session")
        with FileOps() as ops:
            quietly(daemon.tick_all, quiet=True)
        self.assertEqual(ops.writes, [])

    def test_a_project_is_registered_as_its_smns_reads_now(self):
        """The tick re-registers each project off its .smns, whose record
        it no longer writes: a checkout whose .smns stops naming the hub is
        registered without it (the uplink's hub_projects reads project.json),
        though nothing of the project's log moved."""
        project = self.projects[2]
        smns = os.path.join(project.root, ".smns")
        d = json.load(open(smns))
        try:
            d.pop("hub")
            write(smns, d)
            quietly(daemon.tick_all, quiet=True)
            self.assertNotIn("hub", json.load(open(os.path.join(project.home, "project.json"))))
        finally:
            d["hub"] = {"org": ORG}
            write(smns, d)
            quietly(daemon.tick_all, quiet=True)
        self.assertEqual(json.load(open(os.path.join(project.home, "project.json"))).get("hub", {}).get("org"), ORG)

    def test_a_policy_made_unreadable_reads_read_only(self):
        """A file read by stat is opened again once its permissions moved
        (its ctime): the policy that can no longer be read is no policy."""
        policy = sminos.sibling_module("sminos_policy")
        path = os.path.join(SH, "daemon", "policy.json")
        self.assertFalse(policy.read_only())
        os.chmod(path, 0)
        try:
            if os.access(path, os.R_OK):
                self.skipTest("this user reads a file of mode 000")
            self.assertTrue(policy.read_only())
        finally:
            os.chmod(path, 0o600)
        self.assertFalse(policy.read_only())

    def test_a_boot_time_moved_is_read_at_the_next_generation(self):
        """Linux's boot time is read once a cache generation, not once a
        process: a step of the wall clock moves it."""
        proc = tempfile.mkdtemp(dir=T)
        os.makedirs(os.path.join(proc, "4242"))
        hz = os.sysconf("SC_CLK_TCK")
        with open(os.path.join(proc, "4242", "stat"), "w") as f:
            f.write("4242 (x) S 1 4242 4242 0 -1 4194560 0 0 0 0 0 0 0 0 20 0 1 0 %d 0 0\n" % (60 * hz))

        def boot(t):
            with open(os.path.join(proc, "stat"), "w") as f:
                f.write("cpu  0 0 0 0\nbtime %d\n" % t)

        with mock.patch.object(sminos, "PROC", proc):
            boot(1000000)
            sminos.forget_caches()
            self.assertEqual(sminos._linux_start(4242), 1000060)
            boot(1000030)
            self.assertEqual(sminos._linux_start(4242), 1000060, "within a generation, the boot time read")
            sminos.forget_caches()
            self.assertEqual(sminos._linux_start(4242), 1000090)

    def test_a_fork_that_starts_within_a_generation_never_joins(self):
        """The fork markers are listed after the engine's records are read,
        never before: a derive fork whose marker and record both land
        between a listing and that read would otherwise be a session of the
        generation's records with no marker, and join."""
        project = self.projects[0]
        sminos.forget_caches()
        sminos.internal_pids()   # asked first in the generation, as most callers ask
        sid = live_session(project.root)
        marker = os.path.join(SH, "internal", str(PROCS[sid].pid))
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        open(marker, "w").close()
        try:
            sminos.reconcile(project)
            quietly(daemon.tick_all, quiet=True)
            joined = [e for e in sminos.log_read(project) if e["kind"] == "joined" and e.get("session") == sid]
            self.assertEqual(joined, [], "the internal fork never joined")
        finally:
            PROCS[sid].kill()
            PROCS[sid].wait()
            os.unlink(marker)
            for n in os.listdir(os.path.join(HOME, ".claude", "sessions")):
                path = os.path.join(HOME, ".claude", "sessions", n)
                if json.load(open(path)).get("sessionId") == sid:
                    os.unlink(path)
            quietly(daemon.tick_all, quiet=True)

    def test_the_polls_between_ticks_make_and_open_nothing(self):
        rl10 = sminos.sibling_module("sminos_rl10")

        def poll():
            daemon.nudged_at()
            daemon.uplink_wanted()
            rl10.find()

        for _ in range(2):
            poll()
        with FileOps() as ops:
            for _ in range(10):
                poll()
        self.assertEqual((ops.writes, ops.opens), ([], []))


def gitq(*args, cwd=None):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


class QuietMirror(unittest.TestCase):
    """A git-mirrored project's quiet tick runs two git processes, the fetch
    and one look at the refs, where it ran fourteen (2026-10-28: 0.13 s of
    git a mirror every tick): when neither the remote's main nor anything in
    the mirror moved since the last sync left it settled, the claim's check,
    the commits and the merge have nothing to do. Either side moving is
    synced at the next tick, and the tick after is quiet again."""

    @classmethod
    def setUpClass(cls):
        cls.remote = os.path.join(T, "mirror-remote.git")
        gitq("init", "-q", "--bare", cls.remote)
        pid = str(uuid.uuid4())
        cls.root = os.path.join(T, "r", "mirrored")
        os.makedirs(os.path.join(cls.root, ".git"))
        write(os.path.join(cls.root, ".smns"), {"project": pid, "name": "mirrored", "remote": cls.remote})
        write(os.path.join(SH, "projects", pid, "project.json"),
              {"project": pid, "name": "mirrored", "remote": cls.remote, "root": cls.root})
        cls.project = sminos.known_project(pid)
        sminos.log_append(cls.project, "%s/%s" % (MACHINE, uuid.uuid4()), "say", to=[], text="first")
        for _ in range(3):   # attaches, commits and pushes, then settles
            quietly(daemon.tick_all, quiet=True)
        cls.log = daemon.log_dir(cls.project)

    def gits(self):
        """The git processes of one tick in the mirror."""
        spawned = []
        real = subprocess.Popen

        def counted(argv, *a, **k):
            if argv and argv[0] == "git" and self.log in argv:
                spawned.append(argv[argv.index(self.log) + 1])
            return real(argv, *a, **k)

        with mock.patch.object(subprocess, "Popen", counted):
            quietly(daemon.tick_all, quiet=True)
        return spawned

    def remote_files(self):
        return gitq("--git-dir", self.remote, "ls-tree", "-r", "--name-only", "main").split()

    def test_a_quiet_tick_fetches_and_looks(self):
        self.gits()
        self.assertEqual(self.gits(), ["fetch", "for-each-ref"])

    def test_an_append_here_is_pushed(self):
        self.gits()
        w = "%s/%s" % (MACHINE, uuid.uuid4())
        sminos.log_append(self.project, w, "say", to=[], text="later here")
        self.assertIn("push", self.gits())
        self.assertIn(w.replace("/", ".") + ".jsonl", self.remote_files())
        self.gits()
        self.assertEqual(self.gits(), ["fetch", "for-each-ref"])

    def test_an_append_while_it_settles_is_pushed(self):
        """push commits, then looks at the remote without the appenders'
        lock: an append in that window is in no commit, and the state the
        sync keeps as settled must not take it in, or every later tick
        would pass it by."""
        self.gits()
        w = "%s/%s" % (MACHINE, uuid.uuid4())
        sminos.log_append(self.project, "%s/%s" % (MACHINE, uuid.uuid4()), "say", to=[], text="moves the tree")
        real = daemon.ahead

        def append_then_look(log):
            if not os.path.exists(sminos.writer_path(self.project, w)):
                sminos.log_append(self.project, w, "say", to=[], text="in the window")
            return real(log)

        self.assertIn("push", self.gits())   # the first pushed: the next tick syncs whole, and settles
        with mock.patch.object(daemon, "ahead", append_then_look):
            self.gits()   # nothing ahead, as the second is appended while it looks
        for _ in range(3):
            self.gits()
        self.assertIn(w.replace("/", ".") + ".jsonl", self.remote_files())

    def test_a_commit_of_another_process_is_pushed(self):
        """A commit made in the mirror by another hand after the push phase
        found nothing ahead leaves HEAD past the remote's main: never kept
        as settled, so the next tick pushes it."""
        self.gits()
        sminos.log_append(self.project, "%s/%s" % (MACHINE, uuid.uuid4()), "say", to=[], text="moves the tree")
        self.assertIn("push", self.gits())
        name = "%s.%s.jsonl" % (MACHINE, uuid.uuid4())
        real = daemon.ahead

        def commit_then_look(log):
            got = real(log)
            if not os.path.exists(os.path.join(log, name)):
                with open(os.path.join(log, name), "w") as f:
                    f.write(json.dumps({"ts": "2026-10-28T00:00:00.000Z", "writer": name[:-6].replace(".", "/", 1),
                                        "seq": 1, "kind": "say", "session": name[len(MACHINE) + 1:-6], "to": [],
                                        "text": "committed by hand"}) + "\n")
                gitq("add", name, cwd=log)
                gitq("commit", "-q", "-m", "by hand", cwd=log)
            return got

        with mock.patch.object(daemon, "ahead", commit_then_look):
            self.gits()
        for _ in range(3):
            self.gits()
        self.assertIn(name, self.remote_files())

    def test_a_push_from_elsewhere_is_merged(self):
        self.gits()
        other = os.path.join(T, "mirror-other-%s" % uuid.uuid4().hex[:6])
        gitq("clone", "-q", self.remote, other)
        name = "%s.%s.jsonl" % (OTHER, uuid.uuid4())
        with open(os.path.join(other, name), "w") as f:
            f.write(json.dumps({"ts": "2026-10-28T00:00:00.000Z", "writer": name[:-6].replace(".", "/", 1), "seq": 1,
                                "kind": "say", "session": name[len(OTHER) + 1:-6], "to": [], "text": "from mini"})
                    + "\n")
        gitq("add", name, cwd=other)
        gitq("commit", "-q", "-m", "mini", cwd=other)
        gitq("push", "-q", "origin", "HEAD:main", cwd=other)
        self.assertIn("merge", self.gits())
        self.assertTrue(os.path.exists(os.path.join(self.log, name)), "the other machine's writer is in the log")
        self.gits()
        self.assertEqual(self.gits(), ["fetch", "for-each-ref"])


class CheckoutsFromTheReadOnRl10(unittest.TestCase):
    """Machine presence takes a project's checkouts from the feed's rows of
    who joined it from here (Plane.here). A draw at CHECKOUTS_EVERY can
    precede the rows that find a session's new directory: they are drawn
    again once the rows moved them, at the next look — the checkouts posted,
    and whether the project is held or followed."""

    LOOK = 2.0   # s between two of the uplink's looks at the machine's presence (a react's)

    class Lane:
        def __init__(self):
            self.sent = []

        def send(self, frames, then=None):
            self.sent += frames

        def take(self):
            out, self.sent = self.sent, []
            return out

        def posting(self):
            return False

        def close(self):
            pass

    def setUp(self):
        self.cred = {"machine": MACHINE, "org": ORG, "hub": "http://127.0.0.1:9"}
        self.link = fed_link.link(self.cred, {})
        self.addCleanup(self.link.close)
        self.link.log_lane = self.Lane()
        self.sid = str(uuid.uuid4())

    def opened(self, root_here):
        """A project open on the stream, with its root checked out here or not:
        (its id, its root, two directories of it a session may work in)."""
        pid = str(uuid.uuid4())
        root = checkout("co-%s" % pid[:8], pid)
        if not root_here:
            shutil.rmtree(root)
        dirs = []
        for i in (1, 2):
            d = os.path.join(T, "r", "co-%s-wt%d" % (pid[:8], i))
            os.makedirs(os.path.join(d, ".git"))
            write(os.path.join(d, ".smns"), {"project": pid, "name": "co-%s" % pid[:8], "hub": {"org": ORG}})
            dirs.append(d)
        sminos.forget_caches()
        self.link.logs[pid] = sminos.sibling_module("sminos_hublog").HubLog(sminos.known_project(pid), self.cred)
        self.link.opened.add(pid)
        return pid, root, dirs

    def scan(self, pid, now, here):
        """What the look at `now` posts, the feed's rows having found `here` ({session: cwd})."""
        self.link.plane.here[pid] = here
        self.link.machine_presence(now)
        return self.link.log_lane.take()

    @staticmethod
    def posted(frames):
        """[(t, follow, the checkouts' paths)] of the frames."""
        return [(f["t"], f.get("follow", False),
                 [c["path"] for c in f["message"]["body"]["checkouts"]] if f["t"] == "session" else None)
                for f in frames]

    def test_a_new_worktree_goes_at_the_scan_after_the_read(self):
        pid, root, (w1, w2) = self.opened(root_here=True)
        now = 1000.0
        self.assertEqual(self.posted(self.scan(pid, now, {self.sid: w1})),
                         [("hello", False, None), ("session", False, [root, w1])])
        # The session moved to w2 and the daemon appended its `joined`; the
        # deadline's look comes before the feed's rows have it.
        self.assertEqual(self.scan(pid, now + uplink.CHECKOUTS_EVERY, {self.sid: w1}), [])
        self.assertEqual(self.posted(self.scan(pid, now + uplink.CHECKOUTS_EVERY + self.LOOK,
                                               {self.sid: w2})),
                         [("session", False, [root, w2])], "at the next look, not at the next deadline")
        self.assertEqual(self.scan(pid, now + uplink.CHECKOUTS_EVERY + 2 * self.LOOK, {self.sid: w2}), [])

    def test_a_followed_project_is_held_at_the_scan_after_the_read(self):
        """A session that joined from a directory of the project and ended
        between two of the feed's rows leaves no member, only its
        directory: a checkout, so the project is held."""
        pid, _, (w1, _) = self.opened(root_here=False)
        now = 1000.0
        self.assertEqual(self.posted(self.scan(pid, now, {})), [("hello", True, None)])
        self.assertEqual(self.posted(self.scan(pid, now + self.LOOK, {self.sid: w1})),
                         [("hello", False, None), ("session", False, [w1])])
        self.assertTrue(self.link.holds(pid))


class WholeReads(unittest.TestCase):
    """A whole read of a log is merged, and view_of's projection made, again
    only once a file of it moved; each reader still has events of its own."""

    def setUp(self):
        pid = str(uuid.uuid4())
        checkout("whole-%s" % pid[:8], pid)
        self.project = sminos.known_project(pid)
        for i, sid in enumerate(uuid.uuid4() for _ in range(5)):
            remote_member(self.project, str(sid), i)

    def test_a_reader_changes_no_other_readers_events(self):
        first = sminos.log_read(self.project)
        first[0]["kind"] = "changed by a reader"
        second = sminos.log_read(self.project)
        self.assertEqual(second[0]["kind"], "joined")
        self.assertEqual(len(first), len(second))

    def test_an_append_is_read_and_projected(self):
        before = sminos.view_of(self.project, titles=False)
        sid = str(uuid.uuid4())
        remote_member(self.project, sid, 9)
        after = sminos.view_of(self.project, titles=False)
        self.assertNotIn(sid, before.info)
        self.assertIn(sid, after.info)
        self.assertEqual(len(after.events), len(before.events) + 3)
        self.assertEqual(sminos.log_read(self.project)[-1]["session"], after.events[-1]["session"])


class BenchOpensOnRl10(unittest.TestCase):
    """bench_scale.py opens on a small synthetic machine cut over to its
    endpoint (#153 M3e): the real uplink child on RL10's session lane
    against endpoint_standin, its subscribes sent down the connection and E
    read off the `session` frames the stand-in received. An open of a large
    and of a small live session at +0.5 s, every live session in sequence
    after the warm-up, then the pair again after a restart; each line with
    its moment, size and E, and the build each must show: cold at +0.5 s,
    warm at +1 s, and after the restart the build the first uplink saved,
    loaded."""

    def test_the_opens_at_their_moments(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "bench_scale.py"), "opens", SCRIPTS, "--dirs", "3",
                            "--per-dir", "1", "--seats", "4", "--local", "2", "--remote", "1", "--mini", "1",
                            "--says", "2", "--own", "2", "--live", "5", "--large", "1", "--large-rows", "600",
                            "--warm-after", "1", "--rl10"],
                           capture_output=True, text=True, timeout=300,
                           env={k: v for k, v in os.environ.items() if k not in ("HOME", "SMINOS_HOME")})
        lines = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
        missed = [o for o in lines if "incomplete" in o and "moment" in o]
        # A cold-start moment the stream was not ready for is said, not sampled late under its name.
        self.assertEqual(r.returncode, 3 if missed else 0, r.stdout[-2000:] + r.stderr[-2000:])
        for o in missed:
            self.assertIn(o["moment"], ("+0.5 s", "restart +0.5 s"))
            self.assertGreater(o["ready"] or 99, 0.5, "the stream was ready only after the moment, or never")
        opens = [o for o in lines if "moment" in o and "summary" not in o and "incomplete" not in o]
        for moment in ("+0.5 s", "restart +0.5 s"):
            if moment in [o["moment"] for o in missed]:
                continue
            pair = [o for o in opens if o["moment"] == moment]
            self.assertEqual([o["size"] for o in pair], ["large", "small"])
            for o in pair:
                self.assertGreaterEqual(o["sent"], 0.5, "sent at its moment, its offset with it")
                self.assertLess(o["sent"], 0.6, o)
        warm = [o for o in opens if o["moment"] == "+1 s"]
        self.assertEqual(len(warm), 5, "every live session after the warm-up")
        for o in opens:
            self.assertEqual(o["outcome"], "transcript-only (no bridge socket)", o)
            self.assertGreater(o["E"], 0)
        large = [o for o in opens if o["size"] == "large"]
        self.assertTrue(all(o["rows"] == 600 for o in large), large)
        self.assertIn(large[0]["build"], ("cold", "warm"),
                      "a fresh machine holds no saved build: parsed by its first open, or by the warmer before it")
        restarted = [o for o in large if o["moment"] == "restart +0.5 s"]
        for o in restarted:
            self.assertEqual(o["build"], "loaded", "after the restart, the build the first uplink saved")

    def test_a_stand_in_that_fails_to_start_is_ended(self):
        """The endpoint stand-in is stopped when the machine's cut-over
        fails after it started listening (here: the probe wrote no
        identity.json)."""
        sys.path.insert(0, HERE)
        import bench_rig
        import bench_scale
        root = tempfile.mkdtemp(prefix="smo.", dir="/tmp")   # short: a Unix socket's path is bounded
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        env = types.SimpleNamespace(root=root, sh=os.path.join(root, "s"), env={})
        made = []
        real = bench_rig.EndpointHub.__init__

        def init(host, *args, **kwargs):
            real(host, *args, **kwargs)
            made.append(host)
        with mock.patch.object(bench_rig.EndpointHub, "__init__", init), \
                mock.patch.object(bench_scale, "run_child", lambda *a, **k: subprocess.CompletedProcess(a, 1)):
            with self.assertRaisesRegex(RuntimeError, "did not cut the machine over"):
                bench_scale.endpoint_host(env, SCRIPTS)
        host, = made
        self.assertTrue(host.ep.stopping, "the stand-in did not outlive its failed setup")
        self.assertFalse(os.path.exists(host.ep.socket_path))
        self.assertEqual(env.env["SMINOS_RL10"], host.ep.rl10_path(), "the machine was pointed at it")


class BenchChannels(unittest.TestCase):
    """bench_scale.py's channel shapes (CH2's M7) on a small synthetic
    machine: --channels N registers N channels, --held H of them with
    members drawn from the live threads across their projects, placed by
    their own change as `channel add` places one; `verbs` reads from the
    senders' records that they hold the memberships, then times its matched
    pairs, each line a command that succeeded."""

    SMALL = ["--dirs", "3", "--per-dir", "1", "--seats", "4", "--local", "2", "--remote", "2", "--mini", "1",
             "--says", "2", "--own", "2", "--live", "5", "--rooted", "4"]

    def verbs(self, *flags):
        # The scripts named as Concrete Steps names them, relative to where the bench is run from.
        r = subprocess.run([sys.executable, os.path.join(HERE, "bench_scale.py"), "verbs",
                            os.path.relpath(SCRIPTS, PLUGIN_ROOT), *self.SMALL, *flags], capture_output=True,
                           text=True, timeout=600, cwd=PLUGIN_ROOT,
                           env={k: v for k, v in os.environ.items() if k not in ("HOME", "SMINOS_HOME")})
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertNotIn("FAILED", r.stdout, r.stdout)
        return r.stdout

    def test_the_pairs_with_channels(self):
        out = self.verbs("--channels", "3")
        self.assertIn("channels: 3 registered, 3 held; the sender's record holds 3 of them, the other's none", out)
        for label in ("channel show, a machine that knows 1 channel", "channel show, a machine that knows 3 channels",
                      "list, by a thread in 3 channels", "list, by the same thread in none",
                      "say @<alias>, by a thread in 3 channels", "say @<alias>, by a thread in none"):
            self.assertRegex(out, r"(?m)^%s +[0-9.]+ s wall, [0-9.]+ s CPU$" % label.replace("@", "@"))
        self.assertIn("the sender's record holds none of them now", out)

    def test_no_channel(self):
        out = self.verbs("--channels", "0")
        self.assertIn("channels: none on this machine", out)
        for label in ("list, by a thread in none", "say @<alias>, by a thread in none"):
            self.assertRegex(out, r"(?m)^%s +[0-9.]+ s wall, [0-9.]+ s CPU$" % label)
        self.assertNotIn("channel show", out)

    def test_the_plan_of_memberships(self):
        """Who is placed where: the sender in every held channel, the other
        sender in none, the first channel holding every live thread but the
        other sender, each other held channel two more; the rest registered
        with no member."""
        import bench_scale
        live = ["s%d" % i for i in range(6)]
        plan = bench_scale.channel_plan(["c%d" % i for i in range(5)], 3, live)
        self.assertEqual([c for c, _ in plan], ["c0", "c1", "c2", "c3", "c4"])
        held = dict(plan)
        self.assertEqual(held["c0"], ["s0", "s2", "s3", "s4", "s5"])
        for c in ("c1", "c2"):
            self.assertEqual(len(held[c]), 3)
            self.assertEqual(held[c][0], "s0")
            self.assertNotIn("s1", held[c])
        self.assertEqual(held["c3"], [])
        self.assertEqual(held["c4"], [])


class BenchChannelReads(unittest.TestCase):
    """What the bench says of its channel figures when it could not count
    them, and the flags it refuses before it builds anything."""

    def test_a_trace_without_the_hook_installed_is_unobserved(self):
        import bench_scale
        d = tempfile.mkdtemp(prefix="smr.", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, "reads.log")
        self.assertIsNone(bench_scale.daemon_debt_reads(path, 7, 10.0, 20.0), "no trace at all")
        with open(path, "w") as f:
            f.write("12.000 7\n")
        self.assertIsNone(bench_scale.daemon_debt_reads(path, 7, 10.0, 20.0), "reads, but no install line")
        with open(path, "w") as f:
            f.write("installed 5.000 7\ninstalled 5.000 8\n9.000 7\n12.000 7\n15.000 8\n21.000 7\n")
        self.assertEqual(bench_scale.daemon_debt_reads(path, 7, 10.0, 20.0), 1, "its own, inside the window")
        self.assertEqual(bench_scale.daemon_debt_reads(path, 9, 10.0, 20.0), None, "another process's install")
        with open(path, "w") as f:
            f.write("installed 5.000 7\n")
        self.assertEqual(bench_scale.daemon_debt_reads(path, 7, 10.0, 20.0), 0, "installed and nothing read")

    def test_the_flags_are_refused_before_anything(self):
        for flags, said in ((["--held", "2"], "--held needs --channels"),
                            (["--channels", "3", "--held", "4"], "0 <= H <= N"),
                            (["--channels", "-1"], "0 <= H <= N")):
            for mode in ("verbs", "run"):
                r = subprocess.run([sys.executable, os.path.join(HERE, "bench_scale.py"), mode, SCRIPTS, *flags],
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 2, (mode, flags, r.stdout, r.stderr))
                self.assertIn(said, r.stderr)
                self.assertNotIn("built", r.stdout, "refused before the machine was built")


class BenchUploadWindow(unittest.TestCase):
    """The bench's hook, as the uplink runs it: the upload window counts its
    log's turns of Link.upload_pass alone, and an end asked for in the
    middle of a turn is carried out once that turn is counted."""

    def setUp(self):
        import bench_scale
        d = tempfile.mkdtemp(prefix="smu.", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.out = os.path.join(d, "uplink.prof")
        self.ns = {"__name__": "bench_hook"}
        handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGUSR1, signal.SIGUSR2)}
        meta = list(sys.meta_path)

        def restore():
            for sig, h in handlers.items():
                signal.signal(sig, h)
            sys.meta_path[:] = meta
        self.addCleanup(restore)
        with mock.patch.dict(os.environ, {"BENCH_PROFILE": self.out}), \
                mock.patch.object(sys, "argv", ["sminos.py", "daemon", "uplink"]):
            exec(bench_scale.HOOK, self.ns)
        ns = self.ns

        def work(i):
            return i

        class Link:
            def upload_pass(self, hl, live=None, state=None):
                if hl.ending:
                    ns["end"]()   # SIGUSR2, landing inside the turn
                return [work(i) for i in range(10)]

        self.Link = Link
        self.uplink = types.SimpleNamespace(Link=Link)
        patcher = mock.patch.dict(sys.modules, {"sminos_uplink": self.uplink})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.env = mock.patch.dict(os.environ, {"BENCH_PROFILE": self.out})
        self.env.start()
        self.addCleanup(self.env.stop)

    def hl(self, log, ending=False):
        return types.SimpleNamespace(project=types.SimpleNamespace(id=log), ending=ending)

    def counted(self):
        with open(self.out + ".upload") as f:
            return json.load(f)

    def test_an_end_inside_a_turn_publishes_that_turn_counted(self):
        real = self.Link.upload_pass
        with open(self.out + ".mode", "w") as f:
            f.write("upload ch")
        self.ns["begin"]()
        link = self.Link()
        link.upload_pass(self.hl("other"))
        link.upload_pass(self.hl("ch"))
        link.upload_pass(self.hl("ch", ending=True))
        got = self.counted()
        self.assertEqual(got["log"], "ch")
        self.assertEqual(got["counted"][0], 2, "both of its turns, the one the end landed in too; none of another log's")
        self.assertGreaterEqual(got["counted"][1], 22, "each turn's Python calls: itself and its ten")
        self.assertIs(self.Link.upload_pass, real, "the counting is gone with the window")

    def test_an_end_between_turns_publishes_at_once(self):
        with open(self.out + ".mode", "w") as f:
            f.write("upload ch")
        self.ns["begin"]()
        self.Link().upload_pass(self.hl("ch"))
        self.ns["end"]()
        self.assertEqual(self.counted()["counted"][0], 1)


class BenchUploadWindowParent(unittest.TestCase):
    """The bench's side of an upload window, against the hook running in
    this process (its signals sent here) and an upload pass on a thread of
    its own, as the uplink's tick loop: a message is posted only once a turn
    of the log is counted, and a window whose messages are not all accepted
    when it closes gives no count, whatever goes up after."""

    def setUp(self):
        import bench_scale
        self.bench = bench_scale
        d = tempfile.mkdtemp(prefix="smw.", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        out = os.path.join(d, "uplink.prof")
        self.env = types.SimpleNamespace(env={"BENCH_PROFILE": out})
        ns = {"__name__": "bench_hook"}
        handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGUSR1, signal.SIGUSR2)}
        meta = list(sys.meta_path)

        def restore():
            for sig, h in handlers.items():
                signal.signal(sig, h)
            sys.meta_path[:] = meta
        self.addCleanup(restore)
        with mock.patch.dict(os.environ, {"BENCH_PROFILE": out}), \
                mock.patch.object(sys, "argv", ["sminos.py", "daemon", "uplink"]):
            exec(bench_scale.HOOK, ns)
        self.ns = ns
        self.pending, self.accepted = [], []
        self.posted, self.first, self.stop = threading.Event(), threading.Event(), threading.Event()
        self.hold_last = False
        t = self

        def member_project_now():
            return None

        class Link:
            calls = 0

            def upload_pass(self, hl, live=None):
                Link.calls += 1
                if Link.calls == 1:   # a turn already running when the window opens
                    t.first.set()
                    t.posted.wait(3.0)
                while t.pending and not (t.hold_last and len(t.pending) == 1):
                    member_project_now()
                    t.accepted.append(t.pending.pop(0))
        patcher = mock.patch.dict(os.environ, {"BENCH_PROFILE": out})
        patcher.start()
        self.addCleanup(patcher.stop)
        modules = mock.patch.dict(sys.modules, {"sminos_uplink": types.SimpleNamespace(Link=Link)})
        modules.start()
        self.addCleanup(modules.stop)
        hl = types.SimpleNamespace(project=types.SimpleNamespace(id="ch"))

        def turns():
            link = Link()
            while not self.stop.is_set():
                link.upload_pass(hl)
                time.sleep(0.02)
        self.loop = threading.Thread(target=turns, daemon=True)
        self.loop.start()
        self.addCleanup(self.loop.join, 5)
        self.addCleanup(self.stop.set)
        self.assertTrue(self.first.wait(5))

    def post(self, n):
        def act():
            self.pending.extend(range(n))
            self.posted.set()
        return act

    def test_messages_are_posted_once_a_turn_of_the_log_is_counted(self):
        w = self.bench.upload_window(self.env, os.getpid(), "ch", self.post(2), accepted=lambda: len(self.accepted),
                                     k=2, give_up=10)
        self.assertEqual(w["counted"][2], 2, "both messages drawn by counted turns: %r" % (w,))

    def test_a_window_closed_short_of_its_messages_gives_no_count(self):
        self.hold_last = True
        close = signal.getsignal(signal.SIGUSR2)

        def late(*a):   # a turn outside the window takes the last message as the close is asked for
            self.hold_last = False
            while self.pending:
                self.accepted.append(self.pending.pop(0))
            close(*a)
        signal.signal(signal.SIGUSR2, late)
        w = self.bench.upload_window(self.env, os.getpid(), "ch", self.post(2), accepted=lambda: len(self.accepted),
                                     k=2, give_up=1.5)
        self.assertEqual(len(self.accepted), 2, "the last message went up, after the window")
        self.assertNotIn("counted", w)
        self.assertIn("1 of 2", w["failed"])


def processes():
    """{pid: (ppid, command)} of every live process on the machine (zombies left out)."""
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,stat=,command="], capture_output=True, text=True).stdout
    table = {}
    for line in out.splitlines():
        pid, ppid, stat, command = (line.split(None, 3) + [""])[:4]
        if not stat.startswith("Z"):
            table[int(pid)] = (int(ppid), command)
    return table


def descendants(root):
    """{pid: command} of every live process under `root`."""
    table, found, todo = processes(), {}, [root]
    while todo:
        parent = todo.pop()
        for pid, (ppid, command) in table.items():
            if ppid == parent and pid not in found:
                found[pid] = command
                todo.append(pid)
    return found


class BenchStops(unittest.TestCase):
    """bench_scale.py stopped by SIGTERM or SIGINT (a timeout, a harness):
    every process it started — the sessions, `daemon run` and its uplink,
    the stand-in — is stopped, the synthetic machine removed, and it exits
    128 + the signal."""

    SCALE = ["--dirs", "3", "--per-dir", "1", "--seats", "4", "--local", "2", "--remote", "1", "--mini", "1",
             "--says", "2", "--own", "2", "--live", "3"]

    def stopped(self, sig, argv, ready):
        """Runs bench_scale.py `argv`, signals it once `ready(commands, output)`
        holds of its descendants' command lines and its output, and checks
        what it leaves."""
        out_path = os.path.join(tempfile.mkdtemp(dir=T), "bench.out")
        with open(out_path, "w") as out_file:
            bench = subprocess.Popen([sys.executable, os.path.join(HERE, "bench_scale.py"), *argv, *self.SCALE],
                                     stdout=out_file, stderr=subprocess.STDOUT,
                                     env={k: v for k, v in os.environ.items() if k not in ("HOME", "SMINOS_HOME")})
        started = {}

        def output():
            with open(out_path) as f:
                return f.read()

        def left():
            table = processes()
            return {pid: c for pid, c in started.items() if table.get(pid, (0, None))[1] == c}
        try:
            deadline = time.time() + 120
            while time.time() < deadline and bench.poll() is None:
                started = descendants(bench.pid)
                if ready(list(started.values()), output()):
                    break
                time.sleep(0.2)
            else:
                self.fail("the bench never got there: %s\n%s" % (sorted(started.values()), output()))
            bench.send_signal(sig)
            bench.wait(90)
            self.assertEqual(bench.returncode, 128 + sig, output())
            deadline = time.time() + 15
            while left() and time.time() < deadline:
                time.sleep(0.2)
            self.assertEqual(left(), {}, "left running after the bench's %s:\n%s" % (sig.name, output()))
            built = next(line.split()[1] for line in output().splitlines() if line.startswith("built "))
            self.assertFalse(os.path.exists(built), "the synthetic machine was left on disk")
        finally:
            if bench.poll() is None:
                bench.kill()
                bench.wait()
            for pid in left():
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            for line in output().splitlines():
                if line.startswith("built /tmp/smb-"):
                    shutil.rmtree(line.split()[1], ignore_errors=True)

    def mid_warmup(self, sig, *mode):
        self.stopped(sig, ["run", SCRIPTS, *mode, "--warmup", "120", "--seconds", "60"], lambda commands, _: (
            any("daemon uplink" in c for c in commands) and any("endpoint_standin.py" in c for c in commands)
            and sum(c.startswith("sleep 86399") for c in commands) == 3))

    def test_sigterm_on_rl10(self):
        self.mid_warmup(signal.SIGTERM, "--rl10")

    def test_sigint_on_rl10(self):
        self.mid_warmup(signal.SIGINT, "--rl10")

    def test_sigterm_mid_tick_in_process(self):
        """`tick` runs the daemon's tick_all in the bench's own process,
        which takes a SystemExit as one project's failure: the stop still
        ends the run there, not after every tick asked for."""
        self.stopped(signal.SIGTERM, ["tick", SCRIPTS, "--ticks", "100000"], lambda commands, out: (
            "steady tick" in out and sum(c.startswith("sleep 86399") for c in commands) == 3))

    def test_a_signal_while_a_child_starts_unwinds_only_once_it_is_known(self):
        """A signal that lands while spawn (or run_child, which waits for its
        child) starts a child is raised only once the child is in STARTED,
        so the end's sweep finds it."""
        sys.path.insert(0, HERE)
        import bench_scale
        real = subprocess.Popen
        self.addCleanup(bench_scale._SIGNAL.update, got=None, raised=False, shield=0)

        def popen(*args, **kwargs):
            p = real(*args, **kwargs)
            bench_scale._on_signal(signal.SIGTERM, None)
            return p
        for start in (bench_scale.spawn, bench_scale.run_child):
            with self.subTest(start.__name__):
                bench_scale._SIGNAL.update(got=None, raised=False, shield=0)
                with mock.patch.object(bench_scale.subprocess, "Popen", popen):
                    with self.assertRaises(bench_scale.Stopped):
                        start(["sleep", "86399"])
                child = bench_scale.STARTED[-1]
                self.assertEqual(child.args, ["sleep", "86399"])
                self.addCleanup(child.kill)
                bench_scale.end_started()
                self.assertIsNotNone(child.poll(), "the sweep ended it")


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        for p in SLEEPERS:
            p.kill()
        shutil.rmtree(T, ignore_errors=True)
