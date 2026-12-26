#!/usr/bin/env python3
"""What an idle uplink reads again (both Macs' uplinks at 11-13 % of a
core with nothing happening, the MacBook's making 7,550 file syscalls a
second, 2026-11-11): uplink.json read by stat, and once a project's upload pass;
where a session whose directory may not be read is recorded, told from
each log directory's listing (taken again only once the directory moved,
and looked up by the session's file names: M7 of the events spec), never by
opening every project's files under every name, and the registrations from
the listing alone; the working directory asked only for a path inside a protected
folder; the plugin manifest read by stat; the words and reach passes on the shared
merged log, its addressee index built once while no file moved; and the
host pass walking only a host file that moved or holds something past its
cursor; and (2026-11-12) a member's frame built once per state of its
record, row, launch and visibility, what a writer's name says worked out
once per name, a bridge's socket taken from the listing rather than a stat,
a registration's project made once while the file holds, and the host
store listed again only once its directory moved. Counted by wrapping the calls, never timed. Hermetic: every test
has its own HOME and SMINOS_HOME under one temporary directory.
Run: python3 -B sminos/tests/test_idle_reads.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import builtins
import collections
import contextlib
import heapq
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
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smi.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "DAEMON_HOST",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0")
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import sminos  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_uplink as uplink  # noqa: E402
import fed_link  # noqa: E402 — a Link on the projection (a standalone feed)
from rl10_identity import write_identity  # noqa: E402

S1 = "6f000001-0000-4000-8000-0000000000f1"
S2 = "6f000002-0000-4000-8000-0000000000f2"
S3 = "6f000003-0000-4000-8000-0000000000f3"
S4 = "6f000004-0000-4000-8000-0000000000f4"
S5 = "6f000005-0000-4000-8000-0000000000f5"
S9 = "6f000009-0000-4000-8000-0000000000f9"
DEV = {"kind": "device", "member": "mem-1", "device": "dev-a", "keyId": "k-dev-a"}


class Calls:
    """The file calls made while it is installed: (call, path, whether it
    raised OSError), for builtins.open, os.stat, os.listdir, os.scandir,
    os.getcwd and os.open (as "osopen": a directory listed by its
    descriptor is opened so)."""

    def __init__(self):
        self.made = []

    @contextlib.contextmanager
    def counting(self):
        real = {"open": builtins.open, "stat": os.stat, "listdir": os.listdir, "scandir": os.scandir,
                "getcwd": os.getcwd, "osopen": os.open}

        def wrap(name, fn):
            def call(*args, **kwargs):
                path = os.fspath(args[0]) if args and isinstance(args[0], (str, bytes, os.PathLike)) else ""
                try:
                    out = fn(*args, **kwargs)
                except OSError:
                    self.made.append((name, path, False))
                    raise
                self.made.append((name, path, True))
                return out
            return call
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch("builtins.open", wrap("open", real["open"])))
            for name in ("stat", "listdir", "scandir", "getcwd"):
                stack.enter_context(mock.patch("os." + name, wrap(name, real[name])))
            stack.enter_context(mock.patch("os.open", wrap("osopen", real["osopen"])))
            yield self

    def of(self, name, path=None, ok=None):
        return [c for c in self.made if c[0] == name and (path is None or c[1] == path)
                and (ok is None or c[2] == ok)]


class Lane:
    """A Link's lane that keeps what it is sent, written as taken at once."""

    def __init__(self, run_thens=True):
        self.sent, self.run_thens = [], run_thens

    def send(self, frames, then=None):
        self.sent += frames
        if then is not None and self.run_thens:
            then()

    def posting(self):
        return False

    def queued(self):
        return 0

    def close(self):
        pass


class Machine(unittest.TestCase):
    """A fresh installation per test, `testhost` cut over into org-1."""

    def setUp(self):
        home = tempfile.mkdtemp(dir=BASE)
        os.environ.update(HOME=os.path.join(home, "h"), SMINOS_HOME=os.path.join(home, "s"))
        for d in (os.environ["HOME"] + "/.claude/sessions", os.environ["SMINOS_HOME"] + "/daemon"):
            os.makedirs(d, mode=0o700)
        self.cut_over()
        rl10._SAID.update(find=None, revoked=None)

    def cut_over(self, name="testhost", former=None):
        write_identity(os.environ["SMINOS_HOME"], name, former=former)
        sminos.forget_caches()

    def project(self, name):
        pid = "6f00%04d-0000-4000-8000-%012d" % (len(name), sum(map(ord, name)))
        p = sminos.make_project(pid, name, "", "", {"url": "http://127.0.0.1:9", "org": "org-1"})
        sminos.project_path(p, "log")
        sminos.forget_caches()
        return sminos.find_project(pid)

    def link(self):
        cred = {"org": "org-1", "hub": "http://127.0.0.1:9", "machine": "testhost", "key": None}
        link = fed_link.link(cred, {})
        self.addCleanup(link.close)
        link.generation = 1
        link.log_lane = link.session_lane = Lane()
        link.members_before = lambda project, sessions: True   # the member frames are another test's
        return link

    def write_lines(self, project, writer, events, store="log"):
        """Events written as a writer file holds them, under any writer name."""
        path = sminos.store_path(project, store, writer)
        with open(path, "a") as f:
            for e in events:
                f.write(json.dumps({"writer": writer, **e}) + "\n")


# ------------------------------------------------------------- A: uplink.json


class UplinkState(Machine):
    def setUp(self):
        super().setUp()
        self.p = self.project("work")
        self.hl = hublog.HubLog(self.p, {"key": None, "machine": "testhost"})
        self.path = os.path.join(self.p.home, hublog.STATE_FILE)
        self.w = "testhost/" + S1
        self.hl.save({"host_sent": {self.w: 1}, "voided": {}, "dead": {}})

    def test_an_unchanged_file_is_not_opened_again(self):
        link = self.link()
        sminos.log_append(self.p, self.w, "say", to=[], text="one")
        self.hl.on_have({"have": {}})
        self.hl.notices_owed = False
        link.upload(self.hl)
        link.host_pass(self.hl)
        calls = Calls()
        with calls.counting():
            link.upload(self.hl)
            link.host_pass(self.hl)
            self.hl.state()
            self.hl.dead(), self.hl.voided(), self.hl.host_sent(), self.hl.spent()
        self.assertEqual(calls.of("open", self.path), [], "read by stat while it holds still")
        self.assertTrue(calls.of("stat", self.path))

    def test_one_pass_reads_it_once(self):
        """The draw's dead and voided, and the host pass's cursor: one read.
        A write's continuation, which reads it to change it, runs between
        reacts (the lane's ("sent", thens)), not in the pass; the window's
        look after the draw (owes_upload) asks it again, a stat while it
        holds still."""
        link = self.link()
        link.log_lane = link.session_lane = Lane(run_thens=False)
        sminos.log_append(self.p, self.w, "say", to=[], text="one")
        sminos._append(self.p, self.w, [{"kind": "message", "session": S1, "text": t} for t in ("sent", "not yet")],
                       store=sminos.HOST_STORE)   # the cursor is at 1
        self.hl.on_have({"have": {}})
        self.hl.notices_owed = False
        calls = Calls()
        with calls.counting():
            link.upload_pass(self.hl)
        kinds = [f.get("t") for f in link.log_lane.sent]
        self.assertIn("events", kinds, "a fresh draw uploaded")
        self.assertIn("session", kinds, "and the host pass sent")
        self.assertLessEqual(len(calls.of("open", self.path)), 1, "read once in the pass")

    def test_a_save_and_an_outside_rename_are_seen_at_the_next_read(self):
        self.assertEqual(self.hl.host_sent(), {self.w: 1})
        self.hl.keep_host_sent({self.w: 4})
        self.assertEqual(self.hl.host_sent(), {self.w: 4}, "a save")
        tmp = self.path + ".outside"
        Path(tmp).write_text(json.dumps({"host_sent": {self.w: 7}}))
        os.replace(tmp, self.path)
        self.assertEqual(self.hl.host_sent(), {self.w: 7}, "a rewrite by rename from outside")
        Path(tmp).write_text("[1, 2]")
        os.replace(tmp, self.path)
        self.assertEqual(self.hl.state(), {}, "not a JSON object")
        os.unlink(self.path)
        self.assertEqual(self.hl.state(), {}, "missing")

    def test_a_caller_changing_its_dict_changes_no_one_elses(self):
        d = self.hl.state()
        d["host_sent"][self.w] = 99
        d["notices"] = ["x"]
        self.assertEqual(self.hl.state(), {"host_sent": {self.w: 1}, "voided": {}, "dead": {}})
        self.assertIsNot(self.hl.state(), self.hl.state())


# ------------------------------------------------------------- D: the plugin manifest


class Desk(Machine):
    def test_the_manifest_is_read_by_stat(self):
        """desk(), in every project's presence: the version it reports read
        again only once the manifest moved (a bump alone restarts nothing)."""
        version = json.loads(Path(hublog.PLUGIN_MANIFEST).read_text())["version"]
        hublog.desk()
        calls = Calls()
        with calls.counting():
            got = [hublog.desk()["sminos"] for _ in range(3)]
        self.assertEqual(got, [version] * 3)
        self.assertEqual(calls.of("open", hublog.PLUGIN_MANIFEST), [])
        manifest = Path(BASE, "plugin.json")
        manifest.write_text(json.dumps({"version": "9.9.9"}))
        with mock.patch.object(hublog, "PLUGIN_MANIFEST", str(manifest)):
            self.assertEqual(hublog.desk()["sminos"], "9.9.9")
            tmp = Path(BASE, "plugin.json.tmp")
            tmp.write_text(json.dumps({"version": "9.9.10"}))
            os.replace(tmp, manifest)
            self.assertEqual(hublog.desk()["sminos"], "9.9.10", "a new manifest is seen")
            manifest.write_text("[]")
            self.assertEqual(hublog.desk()["sminos"], "unknown")


# ------------------------------------------------------------- B: where a session is recorded


def old_writer_events(project, host, session):
    """recorded_project's read as it was at 1.46.0 (sminos._writer_events): the reference."""
    where = os.path.join(project.home, "log")
    paths = [os.path.join(where, "%s.%s.jsonl" % (host, session))]
    base = "%s/%s" % (host, session)
    paths += [sminos.writer_path(project, w) for w in sorted(sminos.audience_module().streams_of(project))
              if sminos.writer_base(w) == base]
    files = []
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                files.append([e for e in map(sminos.parse_event, f) if e])
        except OSError:
            continue
    if len(files) <= 1:
        return files[0] if files else []
    return list(heapq.merge(*files, key=lambda e: e["ts"]))


def old_own_events(project, session):
    return [e for host, held in sminos.machine_identity()[1].items() if session in held
            for e in old_writer_events(project, host, session)] \
        + old_writer_events(project, sminos.host_name(), session)


def old_recorded_project(session):
    import glob
    best, at = None, ""
    for path in glob.glob(os.path.join(sminos.projects_root(), "*", "project.json")):
        p = sminos.known_project(os.path.basename(os.path.dirname(path)))
        last = next((e for e in reversed(old_own_events(p, session)) if e["kind"] in sminos.MEMBERSHIP), None) \
            if p is not None else None
        if last is not None and last["kind"] == "joined" and str(last.get("ts") or "") >= at:
            best, at = p, str(last.get("ts") or "")
    return sminos.Guessed(*best) if best is not None else None


def old_last_project(session):
    import glob
    best, at = None, ""
    for path in glob.glob(os.path.join(sminos.projects_root(), "*", "project.json")):
        p = sminos.known_project(os.path.basename(os.path.dirname(path)))
        last = next((e for e in reversed(old_own_events(p, session)) if e["kind"] in sminos.MEMBERSHIP), None) \
            if p is not None else None
        if last is not None and str(last.get("ts") or "") >= at:
            best, at = (p, last), str(last.get("ts") or "")
    if best is not None and best[1]["kind"] == "retired" and best[1].get("reason") == "moved":
        dest = str(best[1].get("project") or "")
        return sminos.known_project(dest) if dest and sminos.valid_name(dest) else None
    return best[0] if best is not None else None


def old_registered_roots():
    """_registered_at's roots as the read before M7 made them: every registration globbed and parsed."""
    import glob
    roots = {}
    for path in sorted(glob.glob(os.path.join(glob.escape(sminos.projects_root()), "*", "project.json"))):
        pid = os.path.basename(os.path.dirname(path))
        roots.setdefault(str(sminos.registration(pid).get("root") or ""), []).append(pid)
    return roots


def old_org_directory():
    """sminos.org_directory as the read before M7 made it: daemon/org.json parsed and walked at every call."""
    try:
        d = sminos.json_at(sminos.org_path())
    except (OSError, ValueError):
        return None
    if not (isinstance(d, dict) and isinstance(d.get("projects"), list) and isinstance(d.get("machines"), list)):
        return None
    projects = [p for p in d["projects"] if isinstance(p, dict) and isinstance(p.get("id"), str)]
    machines = [m for m in d["machines"] if isinstance(m, dict) and isinstance(m.get("name"), str)]
    retired = {m["name"] for m in machines if m.get("retired") is True}
    retired |= {str(p.get("machine") or p.get("name") or "") for p in projects
                if p.get("kind") == "machine" and p.get("retired") is True and not sminos.is_channel_id(p["id"])}
    by_id = {}
    for p in projects:
        by_id.setdefault(p["id"], p)
    return {"projects": projects, "machines": machines, "at": str(d.get("at") or ""),
            "retired": frozenset(n.lower() for n in retired if n), "locations": sminos._stated(d.get("locations")),
            "declared": sminos._declared(d.get("locations")), "by_id": by_id}


class Recorded(Machine):
    """Six projects; S1 joined in two of them, the later one its own; S2
    held under the machine's former name; S3's only file an audience
    stream; S4 moved out of one project to another; S5 recorded nowhere."""

    def setUp(self):
        super().setUp()
        self.cut_over(former={"oldhost": [S2]})
        self.ps = [self.project("p%d" % i) for i in range(6)]
        p0, p1, p2, p3, p4, p5 = self.ps

        def ev(seq, minute, kind, session, **fields):
            return {"ts": "2026-11-01T00:%02d:00.000Z" % minute, "seq": seq, "kind": kind, "session": session,
                    **fields}
        self.write_lines(p0, "testhost/" + S1, [ev(1, 1, "joined", S1), ev(2, 2, "retired", S1, reason="ended")])
        self.write_lines(p1, "testhost/" + S1, [ev(1, 3, "joined", S1)])
        self.write_lines(p2, "oldhost/" + S2, [ev(1, 5, "joined", S2)])
        self.write_lines(p3, "testhost/" + S2, [ev(1, 4, "joined", S2)])
        stream = sminos.stream_writer("testhost/" + S3, ["mem-1"])
        sminos.audience_module().keep_stream(p4, stream, ["mem-1"])
        self.write_lines(p4, stream, [ev(1, 6, "joined", S3)])
        self.write_lines(p5, "testhost/" + S4, [ev(1, 7, "joined", S4),
                                                ev(2, 8, "retired", S4, reason="moved", project=p0.id)])
        self.write_lines(p2, "mini/" + S9, [ev(1, 9, "joined", S9)])   # another machine's: never this session's
        Path(sminos.projects_root(), ".hidden", "log").mkdir(parents=True)
        unregistered = Path(sminos.projects_root(), "no-registration", "log")
        unregistered.mkdir(parents=True)
        (unregistered / ("testhost.%s.jsonl" % S5)).write_text(
            json.dumps({"writer": "testhost/" + S5, **ev(1, 9, "joined", S5)}) + "\n")
        sminos.forget_caches()
        self.sessions = (S1, S2, S3, S4, S5, S9)

    def test_the_answers_are_the_old_ones(self):
        expected = {s: (old_recorded_project(s), old_last_project(s)) for s in self.sessions}
        p0, p1, p2, _, p4, _ = self.ps
        self.assertEqual({s: tuple(p and p.id for p in got) for s, got in expected.items()},
                         {S1: (p1.id, p1.id), S2: (p2.id, p2.id), S3: (p4.id, p4.id), S4: (None, p0.id),
                          S5: (None, None), S9: (None, None)}, "the reference reads the cases this test meant")
        sminos.forget_caches()
        got = {s: (sminos.recorded_project(s), sminos.last_project(s)) for s in self.sessions}
        self.assertEqual(got, expected)
        self.assertTrue(all(sminos.guessed(r) for r, _ in got.values() if r is not None))

    def test_no_failed_open_and_one_listing_of_each_log_a_generation(self):
        logs = {os.path.join(p.home, "log") for p in self.ps}
        for generation in range(2):
            sminos.forget_caches()
            calls = Calls()
            with calls.counting():
                for s in self.sessions:
                    sminos.recorded_project(s)   # last_project reads as 1.46.0 did (below)
            self.assertEqual(calls.of("open", ok=False), [], "no open of a file that is not there")
            listed = collections.Counter(c[1] for c in calls.made if c[0] in ("listdir", "scandir", "osopen"))
            self.assertTrue(logs <= set(listed), listed)
            self.assertEqual({d: n for d, n in listed.items() if d.endswith("/log") and n > 1}, {},
                             "generation %d" % generation)
            self.assertEqual([c for c in calls.of("stat", ok=False) if c[1].endswith("streams.json")], [],
                             "no project's missing streams.json asked once per session")

    def test_last_project_reads_the_files_as_they_are_when_asked(self):
        """last_project decides membership while the statements are unknown
        (_session_project takes it as the session's project, and a
        reconciliation can move it there), so it never answers from a
        listing another session's lookup took earlier in the generation: a
        writer file made since is read."""
        p3 = self.ps[3]
        self.listings_taken()
        self.write_lines(p3, "testhost/" + S5, [{"ts": "2026-11-01T00:30:00.000Z", "seq": 1, "kind": "joined",
                                                 "session": S5}])
        self.assertEqual(sminos.last_project(S5), old_last_project(S5))
        self.assertEqual(sminos.last_project(S5).id, p3.id)

    def test_last_project_reads_a_stream_made_since_another_lookup(self):
        p1 = self.ps[1]
        self.listings_taken()
        stream = sminos.stream_writer("testhost/" + S5, ["mem-2"])
        sminos.audience_module().keep_stream(p1, stream, ["mem-2"])
        self.write_lines(p1, stream, [{"ts": "2026-11-01T00:31:00.000Z", "seq": 1, "kind": "joined", "session": S5}])
        self.assertEqual(sminos.last_project(S5), old_last_project(S5))
        self.assertEqual(sminos.last_project(S5).id, p1.id)

    def listings_taken(self):
        """A new generation, in which another session was asked about first."""
        sminos.forget_caches()
        sminos.recorded_project(S1)
        sminos.last_project(S1)

    def test_the_registrations_from_the_listing_alone(self):
        """known_projects, every scan: the registrations in sorted(glob)'s
        order, a directory with none passed by, with no lstat of each."""
        import glob
        for pid in ("a", "a-b"):   # "a-b/" sorts before "a/" as a path, after "a" as a name
            Path(sminos.projects_root(), pid).mkdir()
            Path(sminos.projects_root(), pid, "project.json").write_text(
                json.dumps({"project": pid, "name": pid, "remote": "", "root": ""}))
        expected = [os.path.basename(os.path.dirname(path))
                    for path in sorted(glob.glob(os.path.join(sminos.projects_root(), "*", "project.json")))]
        with mock.patch("os.lstat", side_effect=AssertionError("lstat")):
            got = [p.id for p in sminos.known_projects([])]
        self.assertEqual(got, [pid for pid in expected])
        self.assertNotIn("no-registration", got)

    def test_a_file_made_is_seen_in_the_next_generation(self):
        self.assertIsNone(sminos.recorded_project(S5))
        p3 = self.ps[3]
        self.write_lines(p3, "testhost/" + S5, [{"ts": "2026-11-01T00:30:00.000Z", "seq": 1, "kind": "joined",
                                                 "session": S5}])
        sminos.forget_caches()
        self.assertEqual(sminos.recorded_project(S5).id, p3.id)
        self.assertEqual(sminos.last_project(S5).id, p3.id)


class Holders(Machine):
    """M7 of the events spec: where a session is recorded, told from log
    listings kept beyond their generation under each directory's stat key
    and an index of the writer files they hold (sminos._holding_projects):
    the old read's answers through every change a log directory meets, no
    directory that held still listed again, and one session's lookup
    looking through no project's listing that holds none of its files."""

    HOSTS = ("testhost", "oldhost", "mini")

    def age(self):
        """Every directory written so far past the racy window (sminos.REGISTRY_RACY_NS): a listing taken now is
        kept."""
        time.sleep(sminos.REGISTRY_RACY_NS / 1e9 + 0.05)

    def log_listings(self, calls):
        return [c[1] for c in calls.made if c[0] in ("listdir", "scandir", "osopen") and c[1].endswith(os.sep + "log")]

    def answers(self, sessions):
        """(the answers, the log directories this generation listed), each checked against the read before M7
        (old_recorded_project: every registration globbed, every own file read whole)."""
        sminos.forget_caches()
        calls = Calls()
        with calls.counting():
            got = {s: sminos.recorded_project(s) for s in sessions}
        sminos.forget_caches()
        reference = {s: old_recorded_project(s) for s in sessions}
        self.assertEqual(got, reference)
        return got, self.log_listings(calls)

    def test_the_answers_are_the_old_reads_through_every_change_a_log_meets(self):
        rnd = random.Random(7)
        sessions = ["6f1000%02d-0000-4000-8000-0000000000%02d" % (i, i) for i in range(8)]
        self.cut_over(former={"oldhost": sessions[:3]})
        ps = [self.project("h%d" % i) for i in range(10)]
        clock = iter(range(1, 100000))
        locked = []
        self.addCleanup(lambda: [os.chmod(d, 0o700) for d in locked])

        def event(session):
            kind = rnd.choice(("joined", "joined", "retired"))
            return {"ts": "2026-11-01T00:00:00.%06dZ" % next(clock), "seq": next(clock), "kind": kind,
                    "session": session}

        def write(p):
            s = rnd.choice(sessions)
            host = rnd.choice(self.HOSTS)
            if rnd.random() < 0.25:
                writer = sminos.stream_writer("%s/%s" % (host, s), ["mem-%d" % rnd.randrange(3)])
                sminos.audience_module().keep_stream(p, writer, ["mem-1"])
            else:
                writer = "%s/%s" % (host, s)
            self.write_lines(p, writer, [event(s)])

        def change(p):
            """One change of a log directory; the shapes a kept listing must not miss."""
            d = os.path.join(p.home, "log")
            files = sorted(os.listdir(d)) if os.access(d, os.R_OK | os.X_OK) else []
            what = rnd.choice(("append", "new", "new-clock-back", "remove", "rename", "replace", "lock", "unlock"))
            if what == "unlock" or (d in locked and what != "lock"):
                if d in locked:
                    os.chmod(d, 0o700)
                    locked.remove(d)
                return
            if what == "lock" and d not in locked:
                os.chmod(d, 0)   # listed as none: every session's candidate, its files opened (and failing)
                locked.append(d)
            elif what == "append" and files:
                f = os.path.join(d, rnd.choice(files))
                with open(f, "a") as out:
                    out.write(json.dumps({"writer": "x", **event(rnd.choice(sessions))}) + "\n")
            elif what in ("new", "new-clock-back"):
                st = os.stat(d)
                write(p)
                if what == "new-clock-back":   # a writer whose clock went back: the mtime as it was, the ctime moved
                    os.utime(d, ns=(st.st_atime_ns, st.st_mtime_ns))
            elif what == "remove" and files:
                os.remove(os.path.join(d, rnd.choice(files)))
            elif what == "rename" and files:
                os.rename(os.path.join(d, rnd.choice(files)),
                          os.path.join(d, "%s.%s.jsonl" % (rnd.choice(self.HOSTS), rnd.choice(sessions))))
            elif what == "replace":   # the directory replaced whole: another inode, its copy's own times
                tmp = d + ".new"
                shutil.copytree(d, tmp)
                shutil.rmtree(d)
                os.rename(tmp, d)
        for p in ps:
            for _ in range(rnd.randrange(4)):
                write(p)
        for _round in range(3):
            self.age()
            _, listed = self.answers(sessions)
            changed = rnd.sample(ps, 4)
            for p in changed:
                for _ in range(rnd.randrange(1, 3)):
                    change(p)
            _, listed = self.answers(sessions)
            self.assertLessEqual(set(listed), {os.path.join(p.home, "log") for p in changed},
                                 "a directory that held still is not listed again")

    def test_a_file_made_under_a_clock_set_back_or_in_a_directory_replaced_is_seen(self):
        """The edge shapes, each in a log directory whose listing was kept: a writer file made and the
        directory's mtime set back as it was (its ctime moves), and the directory replaced by a copy holding one
        more file and keeping the original's times (another inode)."""
        p0, p1 = self.project("e0"), self.project("e1")
        joined = {"ts": "2026-11-01T00:00:01.000Z", "seq": 1, "kind": "joined"}
        self.write_lines(p0, "testhost/" + S1, [dict(joined, session=S1)])
        self.age()
        self.assertIsNone(self.answers([S2, S3])[0][S2], "listed, and kept")
        d = os.path.join(p0.home, "log")
        st = os.stat(d)
        self.write_lines(p0, "testhost/" + S2, [dict(joined, session=S2)])
        os.utime(d, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(os.stat(d).st_mtime_ns, st.st_mtime_ns)
        got, listed = self.answers([S2, S3])
        self.assertEqual((got[S2].id, listed), (p0.id, [d]))
        self.age()
        self.answers([S2, S3])
        d = os.path.join(p1.home, "log")
        st, tmp = os.stat(d), d + ".new"
        shutil.copytree(d, tmp)
        with open(os.path.join(tmp, "testhost.%s.jsonl" % S3), "w") as f:
            f.write(json.dumps({"writer": "testhost/" + S3, **joined, "session": S3}) + "\n")
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
        shutil.rmtree(d)
        os.rename(tmp, d)
        self.assertEqual(os.stat(d).st_mtime_ns, st.st_mtime_ns)
        got, listed = self.answers([S2, S3])
        self.assertEqual((got[S3].id, listed), (p1.id, [d]))

    def test_a_directorys_guess_is_the_old_reads_through_its_registrations_changes(self):
        """registered_guess and the roots remote_moved asks of (_registered_at): the registrations by their stat
        keys, as known_logs reads them, answering as the glob and parse of every one did."""
        rnd = random.Random(11)
        top = os.path.join(BASE, "guess-roots")
        roots = [os.path.join(top, "r%d" % i) for i in range(4)] + [os.path.join(top, "r0", "sub")]
        asked = roots + [os.path.join(r, "deeper", "x") for r in roots] + [top, "/elsewhere"]
        pids = ["6f5%05d-0000-4000-8000-000000000000" % i for i in range(9)]
        locked = []
        self.addCleanup(lambda: [os.chmod(d, 0o700) for d in locked])

        def register(pid):
            """Registered (again) at a root, a hub project's or a local one's (no guess on an enrolled machine)."""
            pid = pid if rnd.random() < 0.7 else "local-g%s" % pid[3:8]
            os.makedirs(os.path.join(sminos.projects_root(), pid), exist_ok=True)
            sminos.write_json(os.path.join(sminos.projects_root(), pid, "project.json"),
                              {"project": pid, "name": "g", "remote": "", "root": rnd.choice(roots),
                               **({} if pid.startswith("local-") else {"hub": {"org": "org-1"}})})

        def answers():
            sminos.forget_caches()
            got = ([sminos.registered_guess(d) for d in asked], [sminos._registered_at(r) for r in roots + [""]])
            sminos.forget_caches()
            sminos._ROOTS.append(old_registered_roots())   # the generation's roots as the read before M7 made them
            old = ([sminos.registered_guess(d) for d in asked], [sminos._registered_at(r) for r in roots + [""]])
            self.assertEqual(got, old)
        for pid in pids:
            register(pid)
        Path(sminos.projects_root(), "no-registration").mkdir()
        for _round in range(6):
            answers()
            for _ in range(3):
                pid = rnd.choice(sorted(os.listdir(sminos.projects_root())))
                path = os.path.join(sminos.projects_root(), pid, "project.json")
                what = rnd.choice(("again", "remove", "torn", "lock"))
                if what == "again":
                    register(pid if pid.startswith("6f5") else rnd.choice(pids))
                elif what == "remove" and os.path.exists(path):
                    os.remove(path)
                elif what == "torn" and os.path.exists(path):
                    with open(path, "w") as f:
                        f.write('{"project": ')
                elif what == "lock" and os.path.exists(path):
                    os.chmod(path, 0)
                    locked.append(path)
        answers()

    def test_what_a_failed_or_raced_read_found_is_kept_for_no_later_generation(self):
        """The branch review's cases: a log directory moved aside while it was listed, or another standing at
        its path then, is listed again at the next generation; a registration whose read failed after its stat is
        read again; a log whose stat fails is listed by its descriptor, never taken for one that cannot be listed."""
        import errno
        p0, other = self.project("r0"), self.project("r1")
        joined = {"ts": "2026-11-01T00:00:01.000Z", "seq": 1, "kind": "joined", "session": S1}
        self.write_lines(p0, "testhost/" + S1, [joined])
        self.age()
        d, home = os.path.join(p0.home, "log"), p0.home
        real_open = os.open

        def aside(path, *a, **kw):   # the project moved aside and back while its log was being opened
            if path == d:
                os.rename(home, home + ".aside")
                try:
                    return real_open(path, *a, **kw)
                finally:
                    os.rename(home + ".aside", home)
            return real_open(path, *a, **kw)

        def swapped(path, *a, **kw):   # another directory standing at the path while it was opened
            if path == d:
                os.rename(d, d + ".real")
                os.rename(os.path.join(other.home, "log"), d)
                try:
                    return real_open(path, *a, **kw)
                finally:
                    os.rename(d, os.path.join(other.home, "log"))
                    os.rename(d + ".real", d)
            return real_open(path, *a, **kw)
        for race in (aside, swapped):
            sminos._LOG_KEPT.clear()   # no listing kept: this generation lists
            sminos.forget_caches()
            with mock.patch("os.open", race):
                self.assertIsNone(sminos.recorded_project(S1), race.__name__)
            self.assertEqual(self.answers([S1])[0][S1].id, p0.id, race.__name__)
        reg = os.path.join(p0.home, "project.json")
        with open(reg) as f:
            sminos.write_json(reg, dict(json.load(f), root="/somewhere"))
        real_json = sminos._json_keyed
        with mock.patch.object(sminos, "_json_keyed", lambda path: (_ for _ in ()).throw(OSError(errno.EMFILE, "x"))
                               if path == reg else real_json(path)):
            sminos.forget_caches()
            self.assertEqual(sminos._registered_at("/somewhere"), [], "read as registration() reads it")
        sminos.forget_caches()
        self.assertEqual(sminos._registered_at("/somewhere"), [p0.id], "and read again at the next generation")
        real_stat = os.stat
        with mock.patch("os.stat", lambda path, *a, **kw: (_ for _ in ()).throw(OSError(errno.EIO, "x"))
                        if path == d else real_stat(path, *a, **kw)):
            sminos.forget_caches()
            self.assertEqual(sminos._log_listed(os.path.basename(home)), (frozenset(["testhost.%s.jsonl" % S1]),
                                                                          frozenset()))

    def projects_with_sessions(self, n, sessions):
        """`n` projects, each with two writer files of sessions nobody asks about; each session joined in one."""
        ps = []
        for i in range(n):
            p = sminos.make_project("6f4%05d-0000-4000-8000-000000000000" % i, "f%d" % i, "", "",
                                    {"url": "http://127.0.0.1:9", "org": "org-1"})
            sminos.project_path(p, "log")
            ps.append(p)
        sminos.forget_caches()
        ps = [sminos.find_project(p.id) for p in ps]
        for i, p in enumerate(ps):
            for k in range(2):
                other = "6f2%07d-0000-4000-8000-%012d" % (i, k)
                self.write_lines(p, "testhost/" + other, [{"ts": "2026-11-01T00:00:00.000Z", "seq": 1,
                                                           "kind": "joined", "session": other}])
        for i, s in enumerate(sessions):
            self.write_lines(ps[i * 7 % n], "testhost/" + s, [{"ts": "2026-11-01T00:00:01.000Z", "seq": 1,
                                                               "kind": "joined", "session": s}])
        return ps

    def lookups(self, n, sessions):
        """(CPU seconds of every session's lookup but the first's in a generation, the listings those lookups
        took, the log directories the generation listed)."""
        ps = self.projects_with_sessions(n, sessions)
        self.age()
        sminos.forget_caches()
        for s in sessions:
            sminos.recorded_project(s)   # every listing taken, and kept
        best = None
        for _ in range(3):
            sminos.forget_caches()
            calls = Calls()
            with calls.counting():
                self.assertEqual(sminos.recorded_project(sessions[0]).id, ps[0].id)   # the generation's stats
            taken = []
            real = sminos._log_listed
            with mock.patch.object(sminos, "_log_listed", lambda name: taken.append(name) or real(name)):
                t = time.process_time()
                for s in sessions[1:]:
                    sminos.recorded_project(s)
                took = time.process_time() - t
            best = took if best is None else min(best, took)
        return best, taken, self.log_listings(calls)

    def test_a_lookup_costs_the_same_at_ten_times_the_projects_and_lists_nothing_that_held_still(self):
        sessions = ["6f3000%02d-0000-4000-8000-0000000000%02d" % (i, i) for i in range(20)]
        small, taken, listed = self.lookups(20, sessions)
        self.assertEqual(listed, [], "20 projects: a log that held still is not listed again")
        self.assertEqual(len(taken), len(sessions) - 1, "each lookup took its own project's listing alone")
        self.setUp()
        big, taken, listed = self.lookups(200, sessions)
        self.assertEqual(listed, [], "200 projects: a log that held still is not listed again")
        self.assertEqual(len(taken), len(sessions) - 1, "each lookup took its own project's listing alone")
        # Generous slack for loaded runners (the figures, about 1.0 here and 10 before M7, are in the spec's
        # Outcomes): a lookup no longer looks through every project's listing.
        self.assertLess(big, max(small, 0.002) * 3.0, "CPU %.4f s at 200 projects against %.4f s at 20" % (big, small))


class OrgKept(Machine):
    """M7: the org's directory made again only once daemon/org.json moved, and
    a project's entry found by its id: what the old read gives through every
    change of the file."""

    def answers(self, ids):
        sminos.forget_caches()
        got = (sminos.org_directory(), [sminos.org_entry(pid) for pid in ids])
        sminos.forget_caches()
        d = old_org_directory()
        old = (d, [next((p for p in d["projects"] if p["id"] == pid), None) if d else None for pid in ids])
        self.assertEqual(got, old)
        return got

    def test_the_answers_are_the_old_reads_and_a_file_that_held_still_is_not_read_again(self):
        rnd = random.Random(5)
        path = sminos.org_path()
        ids = ["6f6%05d-0000-4000-8000-000000000000" % i for i in range(6)]

        def org(n):
            return {"projects": [{"id": rnd.choice(ids), "name": "p%d" % k, "kind": rnd.choice(("hub", "machine")),
                                  "retired": rnd.random() < .3} for k in range(n)] + ["junk", {"id": 3}],
                    "machines": [{"name": "mini", "retired": rnd.random() < .5}], "at": "2026-11-01T00:00:00Z"}
        self.answers(ids)
        sminos.write_json(path, org(5))
        for _ in range(12):
            what = rnd.choice(("rename", "in-place", "remove", "torn", "same"))
            if what == "rename":
                sminos.write_json(path, org(rnd.randrange(1, 9)))
            elif what == "in-place":
                with open(path, "w") as f:
                    json.dump(org(rnd.randrange(1, 9)), f)
            elif what == "remove" and os.path.exists(path):
                os.remove(path)
            elif what == "torn":
                with open(path, "w") as f:
                    f.write('{"projects": [')
            self.answers(ids)
        sminos.write_json(path, org(5))
        first = self.answers(ids)[0]
        sminos.forget_caches()
        calls = Calls()
        with calls.counting():
            again = sminos.org_directory()
        self.assertIs(again, first, "made once while the file holds")
        self.assertEqual(calls.of("open", path), [])


    def test_what_another_file_at_the_path_held_while_it_was_read_is_kept_for_no_later_generation(self):
        """The branch review's case: the org's directory and a registration read while another directory stood
        in for their parent (swapped in and back around the read) are read again once the path names the
        file again."""
        path = sminos.org_path()
        sminos.write_json(path, {"projects": [{"id": "6f700000-0000-4000-8000-000000000000", "name": "real"}],
                                 "machines": [], "at": ""})
        p = sminos.make_project("6f700001-0000-4000-8000-000000000000", "r", "", "/real-root")
        sminos.project_path(p, "log")
        reg = os.path.join(p.home, "project.json")
        sminos.write_json(reg, {"project": p.id, "name": "r", "remote": "", "root": "/real-root"})
        for target, alt in ((path, {"projects": [{"id": "6f700002-0000-4000-8000-000000000000", "name": "alt"}],
                                    "machines": [], "at": ""}),
                            (reg, {"project": p.id, "name": "r", "remote": "", "root": "/alt-root"})):
            parent = os.path.dirname(target)
            os.makedirs(parent + ".alt")
            sminos.write_json(os.path.join(parent + ".alt", os.path.basename(target)), alt)
            real = sminos._json_keyed

            def swapped(at, target=target, parent=parent):
                if at != target:
                    return real(at)
                os.rename(parent, parent + ".real")
                os.rename(parent + ".alt", parent)
                try:
                    return real(at)
                finally:
                    os.rename(parent, parent + ".alt")
                    os.rename(parent + ".real", parent)
            sminos._ORG_KEPT[0] = None
            sminos._ROOT_OF.clear()
            with mock.patch.object(sminos, "_json_keyed", swapped):
                sminos.forget_caches()
                sminos.org_directory(), sminos._registered_at("")
            sminos.forget_caches()
            self.assertEqual(sminos.org_entry("6f700000-0000-4000-8000-000000000000")["name"], "real")
            self.assertEqual(sminos._registered_at("/real-root"), [p.id])


# ------------------------------------------------------------- C: the working directory


def old_withheld(path):
    if not sminos.TCC or not path:
        return False
    folder = sminos.protected_folder(sminos._abs(path))
    here = sminos._own_cwd()
    return bool(folder) and not (here and sminos._under(here, folder))


class Withheld(Machine):
    def test_no_working_directory_for_a_path_outside_every_folder(self):
        home = os.environ["HOME"]
        outside = [os.path.join(home, "Developer", "app"), "/opt/x", home, os.path.join(home, "Library", "x"), "/"]
        with mock.patch.object(sminos, "TCC", True), mock.patch("os.getcwd", side_effect=AssertionError("asked")):
            for path in outside:
                self.assertFalse(sminos.withheld(path), path)
                self.assertFalse(sminos.read_refused(path), path)

    def test_the_same_refusals_inside_one(self):
        home = os.environ["HOME"]
        inside = [os.path.join(home, "Downloads", "app"), os.path.join(home, "Documents"), "/Volumes/usb/x",
                  os.path.join(home, "Library", "CloudStorage", "d"), os.path.join(home, "Desktop", "a", "b")]
        cwds = [os.path.join(home, "Downloads", "w"), os.path.join(home, "Documents", "z"), "/Volumes/usb", "/tmp",
                None]
        with mock.patch.object(sminos, "TCC", True):
            for cwd in cwds:
                getcwd = mock.Mock(side_effect=OSError("gone")) if cwd is None else mock.Mock(return_value=cwd)
                with mock.patch("os.getcwd", getcwd):
                    for path in inside:
                        old = old_withheld(path)
                        self.assertEqual(sminos.withheld(path), old, (path, cwd))
                        self.assertEqual(sminos.read_refused(path), old, (path, cwd))
        with mock.patch.object(sminos, "TCC", False), mock.patch("os.getcwd", side_effect=AssertionError("asked")):
            self.assertFalse(sminos.withheld(inside[0]), "no protected folders off macOS")


# ------------------------------------------------------------- E: the words and reach passes


def member(sid):
    return sminos.Member(session=sid, short=sid[:8], alias="m", name_source="derived", machine="testhost",
                         local=True, state="idle", state_age=None, charge="", charge_source="", status="", by="",
                         worktree="", seat=None)


class WordsPass(Machine):
    def setUp(self):
        super().setUp()
        self.p = self.project("work")
        self.arrive("hub/mem-1", 1, "human", signer=DEV)          # a person's words: words?
        self.arrive("mini/" + S9, 1, "say", signer=None)           # a peer's: reach?

    def arrive(self, writer, seq, kind, signer):
        e = {"ts": "2026-11-01T01:00:%02d.000Z" % seq, "writer": writer, "seq": seq, "kind": kind, "from": "alice",
             "to": [{"session": S1, "alias": "m"}], "text": "words %d" % seq}
        if signer is not None:
            e["verified"] = {"signer": signer}
        self.assertEqual(hublog.append_verbatim(self.p, e), "appended")
        return e

    def passes(self):
        return sminos.words_due(self.p, [member(S1)]), sminos.reach_due(self.p, [member(S1)])

    def test_an_unchanged_log_is_indexed_once(self):
        with mock.patch.object(sminos, "_addressees", wraps=sminos._addressees) as index:
            first = self.passes()
            second = self.passes()
        self.assertEqual(index.call_count, 1, "two passes, both kinds, over a log no file of which moved")
        self.assertEqual(first, second)
        self.assertEqual([(e["writer"], e["seq"]) for e in first[0][S1]], [("hub/mem-1", 1)])
        self.assertEqual([(e["writer"], e["seq"]) for e in first[1][S1]], [("mini/" + S9, 1)])

    def test_a_member_s_owed_events_are_worked_out_once_while_log_and_record_hold(self):
        first = self.passes()
        with mock.patch.object(sminos, "_owed", wraps=sminos._owed) as owed:
            self.assertEqual(self.passes(), first)
            self.assertEqual(owed.call_count, 0, "the log and the delivery record as they were")
            os.makedirs(os.path.join(self.p.home, "delivered"), exist_ok=True)
            sminos.write_json(os.path.join(self.p.home, "delivered", S1 + ".json"),
                              {"hub/mem-1": {"settled": 1, "pending": None, "attempts": 0}})
            words, reach = self.passes()
            self.assertEqual(owed.call_count, 1, "its record moved: worked out again, once for both passes")
        self.assertEqual(words, {}, "settled: owed no more")
        self.assertEqual([(e["writer"], e["seq"]) for e in reach[S1]], [("mini/" + S9, 1)])

    def test_an_appended_event_is_seen_by_the_next_pass(self):
        self.passes()
        self.arrive("hub/mem-2", 1, "human", signer={**DEV, "member": "mem-2"})
        words, _ = self.passes()
        self.assertEqual(sorted((e["writer"], e["seq"]) for e in words[S1]), [("hub/mem-1", 1), ("hub/mem-2", 1)])

    def test_what_a_pass_hands_out_leaves_the_log_as_it_was(self):
        """The words pass's asks keep the shared events; the frames copy them."""
        before = json.loads(json.dumps(sminos.log_read(self.p)))
        link = self.link()
        link.reach = True
        link.plane = mock.Mock(member_rows={self.p.id: {S1: member(S1)}})
        link.ask_words({self.p.id: self.p})
        self.assertEqual(sorted(h["t"] for h in link.asks.values()), ["reach?", "words?"])
        for frame in link.session_lane.sent:
            frame["event"]["text"] = "changed by a reader of the frame"
        self.assertEqual(sminos.log_read(self.p), before)
        self.assertEqual(json.loads(json.dumps(sminos._store_whole(self.p, "log", shared=True)[1])), before)


# ------------------------------------------------------------- F: the host pass


class HostPass(Machine):
    def setUp(self):
        super().setUp()
        self.p = self.project("work")
        self.hl = hublog.HubLog(self.p, {"key": None, "machine": "testhost"})
        self.link = self.link()
        self.w = "testhost/" + S1

    def host(self, writer, *texts):
        sminos._append(self.p, writer, [{"kind": "message", "session": sminos.writer_session(writer), "text": t}
                                        for t in texts], store=sminos.HOST_STORE)

    def test_an_unchanged_sent_file_is_not_walked_again(self):
        self.host(self.w, "one", "two")
        self.link.host_pass(self.hl)
        self.assertEqual(self.hl.host_sent(), {self.w: 2})
        sent = len(self.link.session_lane.sent)
        with mock.patch.object(self.hl, "is_own", wraps=self.hl.is_own) as own:
            self.link.host_pass(self.hl)
            self.link.host_pass(self.hl)
        self.assertEqual(own.call_count, 0, "nothing in it past the cursor, and it did not move")
        self.assertEqual(len(self.link.session_lane.sent), sent)

    def test_logs_read_whole_are_let_go_of_and_not_read_again_for_nothing(self):
        """The uplink holds no log it once read for good (LOGS_KEEP), and a host file with nothing to send is
        told so by a stat, never read again for it."""
        self.host(self.w, "one")
        self.link.host_pass(self.hl)
        sminos._store_whole(self.p, "log", shared=True)
        path, = self.hl.host_files
        self.assertIn(path, sminos._LOG_FILES)
        self.link.generation = 1
        with mock.patch.object(self.link, "react_passes"):
            self.link.react()
            self.assertIn(path, sminos._LOG_FILES, "kept for the passes that follow")
            self.link.logs_let_go -= uplink.LOGS_KEEP
            self.link.react()
        self.assertEqual((sminos._LOG_FILES, sminos._MERGED, sminos._MEMOS), ({}, {}, {}))
        with mock.patch.object(sminos, "_log_file_held", side_effect=AssertionError("read")):
            self.link.host_pass(self.hl)
        self.host(self.w, "two")
        before = len(self.link.session_lane.sent)
        self.link.host_pass(self.hl)
        self.assertEqual(len(self.link.session_lane.sent), before + 1, "and one that moved is")

    def test_an_appended_event_goes_up_at_the_next_pass(self):
        self.host(self.w, "one")
        self.link.host_pass(self.hl)
        self.link.host_pass(self.hl)
        before = len(self.link.session_lane.sent)
        self.host(self.w, "two")
        self.link.host_pass(self.hl)
        self.assertEqual(len(self.link.session_lane.sent), before + 1)
        self.assertIn('"two"', json.dumps(self.link.session_lane.sent[-1]))
        self.assertEqual(self.hl.host_sent(), {self.w: 2})

    def test_a_cursor_that_went_back_sends_again(self):
        """The skip is the cursor as it is now, not as the file was last walked."""
        self.host(self.w, "one", "two")
        self.link.host_pass(self.hl)
        before = len(self.link.session_lane.sent)
        self.hl.save({**self.hl.state(), "host_sent": {}})
        self.link.host_queued.clear()
        self.link.host_pass(self.hl)
        self.assertEqual(len(self.link.session_lane.sent), before + 2, "both again")

    def test_again_owes_the_last_ones_whatever_the_skip(self):
        self.host(self.w, "one", "two")
        self.link.host_pass(self.hl)
        self.link.host_pass(self.hl)
        before = len(self.link.session_lane.sent)
        self.link.host_pass(self.hl, again=True)
        self.assertEqual(len(self.link.session_lane.sent), before + 2, "each session's last ones")

    def test_a_host_store_that_held_still_is_not_listed_again(self):
        where = os.path.join(self.p.home, sminos.HOST_STORE)
        calls = Calls()
        with calls.counting():
            self.link.host_pass(self.hl)
        self.assertEqual([c[0] for c in calls.made if c[1] == where], ["stat"], "no host store: a stat, no listing")
        self.host(self.w, "one")
        # the clock the listing is judged by, a moment after the directory's change whatever the machine's speed
        now = os.stat(where).st_mtime_ns + 10 ** 8
        with mock.patch.object(hublog, "time", mock.Mock(wraps=hublog.time, time_ns=lambda: now)):
            self.link.host_pass(self.hl)
            self.assertEqual(len(self.link.session_lane.sent), 1)
            calls = Calls()
            with calls.counting():
                self.link.host_pass(self.hl)
        self.assertTrue(calls.of("listdir", where), "a directory changed within RACY_NS: listed again")
        os.utime(where, ns=(os.stat(where).st_atime_ns, os.stat(where).st_mtime_ns - 10 ** 10))   # held still
        self.link.host_pass(self.hl)
        calls = Calls()
        with calls.counting():
            self.link.host_pass(self.hl)
            self.link.host_pass(self.hl)
        self.assertEqual(calls.of("listdir", where) + calls.of("scandir", where), [], "held still: its listing kept")
        self.host("testhost/" + S2, "two")   # a new file moves the directory's mtime
        self.link.host_pass(self.hl)
        self.assertIn('"two"', json.dumps(self.link.session_lane.sent[-1]), "a new writer file, at the next pass")

    def test_a_host_store_replaced_with_its_old_mtime_is_listed_again(self):
        where = os.path.join(self.p.home, sminos.HOST_STORE)
        self.host(self.w, "one")
        old = os.stat(where).st_mtime_ns - 10 ** 10
        os.utime(where, ns=(old, old))   # held still
        self.link.host_pass(self.hl)
        sent = len(self.link.session_lane.sent)
        os.rename(where, where + ".old")
        self.host("testhost/" + S2, "two")   # another directory, another writer
        os.utime(where, ns=(old, old))   # the old one's mtime kept
        shutil.rmtree(where + ".old")
        self.link.host_pass(self.hl)
        self.assertEqual(len(self.link.session_lane.sent), sent + 1, "the new writer's event is sent")
        self.assertIn('"two"', json.dumps(self.link.session_lane.sent[-1]))

    def test_a_rename_of_the_machine_is_followed(self):
        old = "oldhost/" + S2
        self.host(old, "before the rename")
        self.link.host_pass(self.hl)
        self.assertFalse(self.hl.is_own(old))
        self.assertEqual(self.link.session_lane.sent, [], "another machine's name: not this machine's")
        self.cut_over(former={"oldhost": [S2]})
        self.assertTrue(self.hl.is_own(old), "a former name, as the welcome that renamed it says")
        self.link.host_pass(self.hl)
        self.assertEqual(len(self.link.session_lane.sent), 1)
        self.assertIn('"before the rename"', json.dumps(self.link.session_lane.sent[0]))
        self.cut_over()
        self.assertFalse(self.hl.is_own(old), "a name the identity no longer lists")
        self.assertTrue(self.hl.is_own(self.w))


# ------------------------------------------------------------- G: the member frames


class MemberFrames(Machine):
    """A member's frame built once per state of what it is made of: an
    unchanged member costs a stat of its record at each publish, and each
    kind of change is sent at the publish that follows it, as before."""

    def setUp(self):
        super().setUp()
        self.p = self.project("work")
        self.records = sminos.records_module()
        for sid in (S1, S2):
            self.records.establish(sid, {**self.records.default_provenance("launch"), "owners": ["mem-1"]})
        self.link = self.link()
        self.link.visibility = True
        self.link.member_known = {self.p.id: self.p}
        self.rows = self.link.plane.member_rows = {self.p.id: {S1: member(S1), S2: member(S2)}}
        self.launches = {}
        patcher = mock.patch.object(self.link.plane.bridges, "launch", side_effect=self.launches.get)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.publish()

    def publish(self):
        """One publish: (records read, frames built, frames sent)."""
        before = len(self.link.session_lane.sent)
        with mock.patch.object(self.records, "read", wraps=self.records.read) as read, \
                mock.patch.object(uplink, "member_frame", wraps=uplink.member_frame) as built:
            self.link.publish_members(0.0)
        return read.call_count, built.call_count, self.link.session_lane.sent[before:]

    def test_an_unchanged_member_is_neither_read_nor_built_again(self):
        calls = Calls()
        with calls.counting():
            got = [self.publish() for _ in range(3)]
        self.assertEqual(got, [(0, 0, [])] * 3)
        path = self.records.record_path(S1)
        self.assertEqual(calls.of("open", path), [])
        self.assertEqual(len(calls.of("stat", path)), 3, "a stat of its record at each publish")

    def test_a_rewritten_record_is_sent_at_the_next_publish(self):
        rec, changed = self.records.set_policy(S1, lambda _a, s: ("private", s))
        self.assertTrue(changed)
        read, built, sent = self.publish()
        self.assertEqual((read, built), (1, 1), "its record alone")
        self.assertEqual([(f["session"], f["access"], f["policyRev"]) for f in sent],
                         [(S1, "private", rec["policyRev"])])
        self.assertEqual(self.publish(), (0, 0, []))

    def test_a_record_that_cannot_be_read_withdraws_its_frame_until_it_reads(self):
        path = self.records.record_path(S1)
        good = Path(path).read_bytes()
        Path(path).write_text("{not json")
        self.assertEqual(self.publish()[2], [{"t": "member", "session": S1, "gone": True}])
        self.assertEqual(self.publish(), (1, 0, []), "still unreadable: read again, nothing built, nothing sent")
        tmp = path + ".tmp"
        Path(tmp).write_bytes(good)
        os.replace(tmp, path)
        self.assertEqual([f["session"] for f in self.publish()[2]], [S1], "listed again once it reads")
        if os.geteuid() != 0:
            os.chmod(path, 0)   # the same inode, size and mtime: its ctime moved
            self.addCleanup(os.chmod, path, 0o600)
            self.assertEqual(self.publish()[2], [{"t": "member", "session": S1, "gone": True}],
                             "made unreadable in place")

    def read_once(self, of, before):
        """records.read patched so that its next read of session `of` runs
        `before` first (and returns what it returns, if it returns a 1-tuple)."""
        real, left = self.records.read, [1]

        def read(sid, *a, **kw):
            if sid == of and left:
                left.pop()
                got = before(sid)
                if got is not None:
                    return got[0]
            return real(sid, *a, **kw)
        return mock.patch.object(self.records, "read", side_effect=read)

    def test_a_read_that_fails_once_is_read_again_at_the_next_publish(self):
        os.utime(self.records.record_path(S1))   # the stat moved, the record the same
        with self.read_once(S1, lambda sid: (None,)):   # as an open failing with EMFILE
            self.assertEqual(self.publish()[2], [{"t": "member", "session": S1, "gone": True}])
        self.assertEqual([f["session"] for f in self.publish()[2]], [S1], "it reads again: listed again")

    def test_a_record_made_between_the_stat_and_the_read_is_not_kept_for_a_missing_file(self):
        self.rows[self.p.id][S3] = member(S3)
        self.assertEqual([(f["session"], f["owners"]) for f in self.publish()[2]], [(S3, list(sminos.DEFAULT_OWNERS))])

        def establish(sid):
            self.records.establish(sid, {**self.records.default_provenance("launch"), "owners": ["mem-2"]})
        self.rows[self.p.id][S3] = member(S3)._replace(state="busy")   # a miss, its record not there at the stat
        with self.read_once(S3, establish):
            sent = self.publish()[2]
        self.assertIn((S3, ["mem-2"]), [(f["session"], f["owners"]) for f in sent])
        os.unlink(self.records.record_path(S3))
        sent = self.publish()[2]
        self.assertEqual([(f["session"], f["owners"]) for f in sent], [(S3, list(sminos.DEFAULT_OWNERS))])

    def test_a_launch_named_during_the_read_is_in_that_publish(self):
        os.utime(self.records.record_path(S1))

        def named(sid):
            self.launches[S1] = "launch-1"
        with self.read_once(S1, named):
            sent = self.publish()[2]
        self.assertEqual([(f["session"], f.get("launch")) for f in sent], [(S1, "launch-1")])
        self.assertEqual(self.publish(), (0, 0, []), "kept with the launch it was built with")

    def test_a_record_removed_sends_the_defaults(self):
        os.unlink(self.records.record_path(S2))
        sent = self.publish()[2]
        self.assertEqual([(f["session"], f["owners"]) for f in sent], [(S2, list(sminos.DEFAULT_OWNERS))])

    def test_a_launch_a_visibility_and_a_row_change_build_again(self):
        self.launches[S1] = "launch-1"
        _, built, sent = self.publish()
        self.assertEqual((built, [(f["session"], f.get("launch")) for f in sent]), (1, [(S1, "launch-1")]))
        self.link.visibility = False
        _, built, sent = self.publish()
        self.assertEqual(built, 2)
        self.assertEqual([("access" in f) for f in sent], [False, False])
        self.rows[self.p.id][S2] = member(S2)._replace(state="busy")
        _, built, sent = self.publish()
        self.assertEqual((built, [(f["session"], f["state"]) for f in sent]), (1, [(S2, "busy")]))
        self.rows[self.p.id][S2] = self.rows[self.p.id][S2]._replace(state_age=99.0, active_age=3.0)
        self.assertEqual(self.publish(), (0, 0, []), "a reread row whose carried fields held: not built again")

    def test_a_row_gone_is_withdrawn_and_forgotten(self):
        del self.rows[self.p.id][S2]
        self.assertEqual(self.publish()[2], [{"t": "member", "session": S2, "gone": True}])
        self.assertNotIn(S2, self.link.frames)
        self.rows[self.p.id][S2] = member(S2)
        self.assertEqual([f["session"] for f in self.publish()[2]], [S2])

    def test_members_before_reads_the_record_and_sends_a_rewritten_one_first(self):
        self.assertTrue(uplink.Link.members_before(self.link, self.p, {S1}))
        rec, _ = self.records.set_policy(S1, lambda _a, s: ("private", s))
        before = len(self.link.session_lane.sent)
        with mock.patch.object(self.records, "read", wraps=self.records.read) as read:
            self.assertTrue(uplink.Link.members_before(self.link, self.p, {S1}))
        self.assertGreaterEqual(read.call_count, 1, "the record read again before what depends on it")
        self.assertEqual([(f["session"], f["policyRev"]) for f in self.link.session_lane.sent[before:]],
                         [(S1, rec["policyRev"])])


# ------------------------------------------------------------- H: what a writer's name says


def old_writer_session(writer):
    """writer_session as it was at 1.46.2: the reference."""
    m = sminos.STREAM_RE.fullmatch(writer)
    last = (m.group(1) if m else writer).rsplit("/", 1)[-1]
    return last if sminos.UUID_RE.fullmatch(last) else ""


class WriterNames(Machine):
    NAMES = ["testhost/" + S1, "testhost/%s~0123456789abcdef" % S1, "testhost/human", "testhost/human~0123456789abcdef",
             "mini/x", "hub/mem-1", "legacy/" + S2, "a/b/" + S3, "testhost/%s~0123" % S1, "", "plain"]

    def test_it_answers_as_before(self):
        with mock.patch.object(sminos, "WRITER_NAMES_KEPT", 3):
            for _ in range(2):
                for w in self.NAMES:
                    self.assertEqual(sminos.writer_session(w), old_writer_session(w), w)
                    m = sminos.STREAM_RE.fullmatch(w)
                    self.assertEqual(sminos.stream_of(w), (m.group(1), m.group(2)) if m else (w, None), w)
            self.assertLessEqual(len(sminos._WRITER_SESSION), 3)
        self.assertEqual(sminos.stream_of(None), (None, None))

    def test_a_look_again_reads_no_name_again(self):
        p = self.project("work")
        for sid in (S1, S2, S3, S4):
            self.write_lines(p, "testhost/" + sid, [{"seq": 1, "kind": "say", "ts": "2026-11-12T00:00:00.000Z"}])
        log_dir = os.path.join(p.home, "log")
        os.utime(log_dir, ns=(os.stat(log_dir).st_atime_ns, os.stat(log_dir).st_mtime_ns - 10 ** 10))   # held still
        hl = hublog.HubLog(p, {"key": None, "machine": "testhost"})
        whole = hl.writers(own=True)
        self.assertEqual(len(whole), 4)
        stream_re = mock.Mock(wraps=sminos.STREAM_RE)
        uuid_re = mock.Mock(wraps=sminos.UUID_RE)
        with mock.patch.object(sminos, "STREAM_RE", stream_re), mock.patch.object(sminos, "UUID_RE", uuid_re):
            got = [hl.writers(own=True) for _ in range(3)]
        self.assertEqual(got, [whole] * 3)
        self.assertEqual((stream_re.fullmatch.call_count, uuid_re.fullmatch.call_count), (0, 0))


# ------------------------------------------------------------- I: the bridges' answers


class BridgeAnswers(Machine):
    def socket_file(self, sid):
        """A bridge socket's place in the listing (a probe of a file that is
        no socket answers nothing, as a dead bridge's does)."""
        path = sminos.sibling_module("sminos_bridge").endpoint(sid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".new"
        Path(tmp).write_text("")
        os.replace(tmp, path)
        return path

    def settled(self, bridges, sid):
        for _ in range(500):
            with bridges.lock:
                if not bridges.held[sid][3]:
                    return
            import time
            time.sleep(0.01)
        self.fail("the probe did not end")

    def test_a_listed_socket_costs_no_stat_and_a_replaced_one_is_probed(self):
        import sminos_plane as plane
        bridges = plane.Bridges()
        path = self.socket_file(S1)
        socks = plane.bridge_socks()
        self.assertEqual(socks, {S1: os.stat(path).st_ino})
        calls = Calls()
        with calls.counting():
            got = [bridges.answers(S1, 0.0, socks), bridges.answers(S2, 0.0, socks)]
        self.assertEqual(got, [False, False])
        self.assertEqual(calls.of("stat"), [], "the listing stands for the stats")
        self.settled(bridges, S1)
        begun, subs = bridges.probes, bridges.figures["subscriptions"]
        bridges.answers(S1, 1.0, plane.bridge_socks())
        self.assertEqual(bridges.probes, begun, "the same socket, probed within BRIDGE_RECHECK: not again")
        self.socket_file(S1)
        bridges.answers(S1, 1.0, plane.bridge_socks())
        # Its status line asked for too (a subscription is numbered among the probes, Bridges).
        self.assertEqual(bridges.figures["subscriptions"], subs + 1, "a replaced socket: followed again")
        self.assertEqual(bridges.probes, begun + 2, "and probed at the next listing")
        self.settled(bridges, S1)
        os.unlink(path)
        self.assertFalse(bridges.answers(S1, 2.0, plane.bridge_socks()))
        self.assertNotIn(S1, bridges.held, "gone from the listing: forgotten")


# ------------------------------------------------------------- J: the registrations


class Registrations(Machine):
    def test_an_unchanged_registration_makes_no_project_again(self):
        p, q = self.project("work"), self.project("other")
        first = sorted(sminos.known_projects())
        with mock.patch.object(sminos, "make_project", wraps=sminos.make_project) as made:
            self.assertEqual(sorted(sminos.known_projects()), first)
            self.assertEqual(made.call_count, 0)
            path = os.path.join(sminos.projects_root(), q.id, "project.json")
            d = json.loads(Path(path).read_text())
            Path(path + ".tmp").write_text(json.dumps({**d, "name": "renamed"}))
            os.replace(path + ".tmp", path)
            got = {x.id: x.name for x in sminos.known_projects()}
            self.assertEqual(made.call_count, 1, "the rewritten one alone")
        self.assertEqual(got, {p.id: "work", q.id: "renamed"})


# ------------------------------------------------------------- K: the thread store


class ThreadStore(Machine):
    """Every project's reconciliation reads the live thread store, at every
    tick of the daemon and of the uplink (2026-12-13: a stat and a deepcopy
    of each of 166 records, 152 projects a tick, most of `daemon run`'s CPU)."""

    def setUp(self):
        super().setUp()
        import sminos_threads
        self.threads = sminos_threads
        self.store = sminos_threads.store_dir()
        os.makedirs(self.store, mode=0o700)
        self.ids = ["6f0000%02d-0000-4000-8000-0000000000aa" % i for i in range(1, 6)]
        for i, tid in enumerate(self.ids):
            self.write(tid, alias="t%d" % i)
        self.still()

    def write(self, tid, **fields):
        rec = {"v": 1, "thread": tid, "opened": "human", "sessions": [tid], "current": tid, "alias": "",
               "launch": {"cwd": "/w", "options": ["--x"]}, "channels": [], "created": "", "updated": ""}
        sminos.write_json(os.path.join(self.store, tid + ".json"), {**rec, **fields})

    def still(self):
        old = os.stat(self.store).st_mtime_ns - 10 ** 10
        os.utime(self.store, ns=(old, old))   # held still past RACY_NS

    def aliases(self):
        return sorted(t["alias"] for t in self.threads.human_threads())

    def test_a_store_that_held_still_is_a_stat_and_nothing_read(self):
        self.assertEqual(self.aliases(), ["t0", "t1", "t2", "t3", "t4"])
        calls = Calls()
        with calls.counting():
            for _ in range(3):
                self.assertEqual(len(self.threads.human_threads()), 5)
        moved = os.path.join(os.path.dirname(self.store), "moved")   # who lives elsewhere now (sminos_marker)
        self.assertEqual([c[:2] for c in calls.made], [("stat", self.store), ("stat", moved)] * 3,
                         "its directory's stat, and that of the sessions that moved")

    def test_a_record_written_added_or_removed_is_seen_at_the_next_read(self):
        self.aliases()
        self.write(self.ids[0], alias="renamed")
        self.assertEqual(self.aliases(), ["renamed", "t1", "t2", "t3", "t4"], "a rename-write moves the directory")
        self.still()
        self.aliases()
        os.unlink(os.path.join(self.store, self.ids[1] + ".json"))
        self.write("6f000099-0000-4000-8000-0000000000aa", alias="new")
        self.assertEqual(self.aliases(), ["new", "renamed", "t2", "t3", "t4"], "one gone, one made")

    def test_a_store_still_moving_is_read_record_by_record(self):
        self.write(self.ids[0], alias="now")   # its directory moved just now: within RACY_NS
        self.aliases()
        calls = Calls()
        with calls.counting():
            self.aliases()
        self.assertTrue(calls.of("listdir", self.store), "not kept while it may still move")

    def test_a_failed_listing_or_record_read_is_read_again_at_the_next_call(self):
        real = {"listdir": os.listdir, "stat": os.stat, "open": builtins.open}
        one = os.path.join(self.store, self.ids[2] + ".json")

        def failing_once(name, path):
            left = [1]

            def call(p, *args, **kwargs):
                if os.fspath(p) == path and left:
                    left.pop()
                    raise PermissionError(13, "denied", path)
                return real[name](p, *args, **kwargs)
            return call
        for name, path in (("listdir", self.store), ("stat", one), ("open", one)):
            with self.subTest(failed=name):
                self.threads._FILES.clear()   # the record's file opened afresh, as at a process's first read
                self.threads._HUMAN.clear()
                target = "builtins.open" if name == "open" else "os." + name
                with mock.patch(target, failing_once(name, path)):
                    self.assertEqual(len(self.threads.human_threads()), 0 if name == "listdir" else 4)
                    self.assertEqual(len(self.threads.human_threads()), 5, "read again, the store unmoved")

    def test_a_caller_changing_a_record_changes_no_one_elses(self):
        first = self.threads.human_threads()
        first[0]["launch"]["options"].append("--changed")
        first[0]["alias"] = "changed"
        again = self.threads.human_threads()
        self.assertEqual(again[0]["launch"]["options"], ["--x"])
        self.assertNotEqual(again[0]["alias"], "changed")
        got = self.threads.get(self.ids[0])
        got["sessions"].append("x")
        self.assertEqual(self.threads.get(self.ids[0])["sessions"], [self.ids[0]])


def tearDownModule():
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
