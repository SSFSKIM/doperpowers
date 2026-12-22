#!/usr/bin/env python3
"""Item 8 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md
(M2): the golden comparison of the projection's member rows
(sminos_members) with today's `sminos.view_of`, on every E1 case, over
stores written by this version and by older ones:

- a session moving between projects (the dual membership of one tick,
  then the move's two halves), with its bindings;
- joins queued for a writer head: a view holding an append that waits
  (seq None, in no file) and the release that lands it with the ts it was
  said at;
- hand-offs written by earlier versions (1.27.10, before threads; 1.51.0;
  1.95.7, the last before the waiter) and by this one;
- a restart over an older store: a projection built from the files alone
  (its baseline) after an older copy wrote them;
- a sender whose notification arrives after its upload: another
  machine's member whose events are imported, its `say` before its
  `joined`, the projection told late or never (the coverage pass's sync).

Each comparison: view_of first (it reconciles, as the tick does), then the
projection read fresh; the member rows (every field but the ages), seat
rows, retired and ended rows, every session's row (info), sminos's
match_members for every name a member answers to, and the plane's `here`
and `left` (the tombstones), all equal. Comparisons are counted
(GOLDEN_REPORT names a file to write the count and cases to).

Older copies are revisions of this repository extracted by `git archive`
(fetched from origin when the clone lacks them), as test-older-cli.sh
has them; a copy that cannot be had fails the test.
Hermetic: HOME and SMINOS_HOME are temporary, one pair per test; live
sessions are `sleep` processes with engine records the test writes.
Run: python3 -B sminos/tests/test_members_golden.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sminos", "scripts")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smg.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "MAWS_LANE",
            "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "SMINOS_LAUNCH", "CLAUDE_PID",
            "MAWS_LAUNCHED_BY", "CLAUDE_PLUGIN_ROOT", "CLAUDE_PROJECT_DIR"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), DAEMON_HOST="testhost",
                  SMINOS_DERIVE_EVERY="0")
sys.path.insert(0, SCRIPTS)

import sminos  # noqa: E402
import sminos_members as M  # noqa: E402
from seat_fixture import seed_seat  # noqa: E402

# Revisions of this repository, each the merge that released the version (test-older-cli.sh pins the first two).
OLDER = {"1.27.10": "aefb80aa55bb8d95c47341ca21051ba244e103dd",
         "1.51.0": "0387f2b794167fae12113f9ff654c3743e4dcfc7",
         "1.95.7": "7e2e9d67a5b6a9ea43ccd61ad45854c31258b09c"}
COUNT = {"comparisons": 0, "cases": []}


def older_copy(version):
    """The launcher directory of an older sminos, extracted once under BASE."""
    rev = OLDER[version]
    dest = os.path.join(BASE, "copy-" + version)
    scripts = os.path.join(dest, "sminos", "skills", "sminos", "scripts")
    if os.path.isdir(scripts):
        return scripts
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", rev + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", rev], check=True, timeout=300)
    os.makedirs(dest)
    archive = subprocess.run(["git", "-C", top, "archive", rev, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    with open(os.path.join(dest, "sminos", ".claude-plugin", "plugin.json")) as f:
        got = json.load(f)["version"]
    if got != version:
        raise AssertionError("revision %s is sminos %s, not %s" % (rev, got, version))
    return scripts


class Golden(unittest.TestCase):
    VERSION = None   # an older copy that writes the store; None: this code

    def setUp(self):
        home = tempfile.mkdtemp(dir=BASE)
        self.home = home
        os.environ.update(HOME=os.path.join(home, "h"), SMINOS_HOME=os.path.join(home, "s"))
        os.makedirs(os.path.join(os.environ["HOME"], ".claude", "sessions"))
        os.makedirs(os.environ["SMINOS_HOME"])
        self.procs = {}
        self.addCleanup(self.stop_all)
        self.repos = {}
        for name in ("alpha", "beta"):
            root = os.path.join(home, name)
            subprocess.run(["git", "init", "-q", root], check=True)
            self.repos[name] = root
        sminos.forget_caches()
        self.members = M.Members(M.Logs(os.environ["SMINOS_HOME"]))
        self.older = older_copy(self.VERSION) if self.VERSION else None

    def stop_all(self):
        for proc in self.procs.values():
            proc.kill()
            proc.wait()
        sminos.forget_caches()

    def project(self, name):
        sminos.forget_caches()
        p = sminos.resolve_project(self.repos[name])
        sminos.project_path(p, "log")
        return p

    # ------------------------------------------------ sessions

    def session(self, name, repo="alpha", sid=None, source="user"):
        sid = sid or str(uuidlib.uuid4())
        proc = subprocess.Popen(["sleep", "600"])
        self.procs[sid] = proc
        self.record(sid, name, repo, source)
        return sid

    def record(self, sid, name, repo="alpha", source="user"):
        proc = self.procs[sid]
        with open(self.peer_path(proc.pid), "w") as f:
            json.dump({"pid": proc.pid, "sessionId": sid, "cwd": self.repos[repo], "kind": "interactive",
                       "name": name, "nameSource": source, "status": "idle"}, f)
        sminos.forget_caches()

    @staticmethod
    def peer_path(pid):
        return os.path.join(os.environ["HOME"], ".claude", "sessions", "%d.json" % pid)

    def end(self, sid):
        proc = self.procs.pop(sid)
        proc.kill()
        proc.wait()
        os.unlink(self.peer_path(proc.pid))
        sminos.forget_caches()

    def handoff_transcript(self, old, new, repo="alpha"):
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-" + repo)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, old + ".jsonl"), "a") as f:
            for r in ({"type": "user", "sessionId": old, "cwd": self.repos[repo],
                       "message": {"role": "user", "content": "keep going"}},
                      {"type": "assistant", "uuid": "h-" + old[:4], "message": {
                          "role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "ok"}]}},
                      {"type": "continued-in", "sessionId": old, "continuedInSessionId": new}):
                f.write(json.dumps(r) + "\n")
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        sminos.forget_caches()

    # ------------------------------------------------ verbs

    def cli(self, *argv, repo="alpha", session=None):
        """The verb, by the older copy when the case has one, else by this code in this process."""
        if self.older:
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
            if session:
                env["CLAUDE_CODE_SESSION_ID"] = session
            r = subprocess.run([sys.executable, "-B", os.path.join(self.older, "sminos.py"), *argv],
                               cwd=self.repos[repo], env=env, capture_output=True, text=True, timeout=120)
            sminos.forget_caches()
            return r.returncode, r.stdout + r.stderr
        out = io.StringIO()
        here = os.getcwd()
        os.chdir(self.repos[repo])
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                    mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": session} if session else {}):
                try:
                    sminos.main(list(argv))
                    code = 0
                except SystemExit as e:
                    code = e.code or 0
        finally:
            os.chdir(here)
            sminos.forget_caches()
        return code, out.getvalue()

    # ------------------------------------------------ the comparison

    def compare(self, *names, members=None, case=""):
        """Each project's view_of (which reconciles) against the projection's view, read fresh."""
        members = members or self.members
        for name in names:
            p = self.project(name)
            for titles in (False, True):
                sminos.forget_caches()
                theirs = sminos.view_of(p, titles=titles)
                mine = members.view(p, titles=titles, fresh=True)
                diff = M.differences(theirs, mine, info=True)
                self.assertEqual(diff, [], "%s %s titles=%s" % (case, name, titles))
                COUNT["comparisons"] += 1
            self.compare_names(p, members)
            self.compare_plane(p, members)
        if case:
            COUNT["cases"].append("%s %s" % (self.VERSION or "current", case))

    def compare_names(self, p, members):
        sminos.forget_caches()
        theirs_view = sminos.view_of(p, titles=False)
        names = set()
        for m in theirs_view.members:
            names |= {(m.alias, ""), (m.short, ""), (m.session, ""), (m.alias, m.short[:4])}
            names |= {(a, "") for a, _ in m.former_aliases}
        for name, short in sorted(names):
            for alias, ids in ((True, True), (False, True), (True, False)):
                sminos.forget_caches()
                a = sminos.match_members(name, short, [p], alias, ids)
                b = members.match_members(name, short, [p], alias, ids)
                self.assertEqual([(q.id, M.member_key(m)) for q, m in a], [(q.id, M.member_key(m)) for q, m in b],
                                 (name, short, alias, ids))
        idx = members.addresses(p)
        for m in theirs_view.members:
            if m.state != "retired" and not sminos.has_ended(m):
                self.assertIn((m.session, "alias"), idx.get(m.alias, []))
                self.assertIn((m.session, "id"), idx.get(m.short, []))

    @staticmethod
    def plane_read(p):
        """The session plane's own read of a project before the uplink ran on the feed (sminos_plane.Plane.refresh,
        as it read a reconciling view; kept here as the oracle): ({session: cwd} joined from here, {session: when it
        left} of those no member now)."""
        view = sminos.view_of(p, titles=False)
        here = {}
        for sid, r in view.info.items():
            j = (r or {}).get("joined") or {}
            machine = str(j.get("machine") or "")
            if j and (not machine or sminos.is_self(machine, sid)):
                here[sid] = str(j.get("cwd") or "")
        members_ = {m.session for m in view.members if m.local and m.session}
        left = {sid: sminos._ts_epoch((view.info[sid].get("latest") or {}).get("ts"))
                for sid in here if sid not in members_}
        return here, left

    def compare_plane(self, p, members):
        sminos.forget_caches()
        here, left = self.plane_read(p)
        sminos.forget_caches()
        view = members.view(p, fresh=True)
        self.assertEqual(members.here(p, view), here)
        self.assertEqual(members.departures(p, view), left)

    # ------------------------------------------------ the E1 cases

    def test_a_session_moves_between_projects(self):
        mover = self.session("mover")
        stay = self.session("stay")
        self.cli("list")
        self.compare("alpha", case="joined")
        self.record(mover, "mover", "beta")
        # The tick's order: beta's reconciliation joins it before alpha's retires it — one tick's dual membership.
        self.cli("list", repo="beta")
        self.compare("beta", case="move: joined where it went")
        b = self.members.bindings(mover)
        self.assertEqual({x["project"] for x in b["current"]}, {self.project("alpha").id, self.project("beta").id})
        self.cli("list")
        self.assertIn(("retired", "moved"), [(e["kind"], e.get("reason")) for e in sminos.log_read(self.project("alpha"))
                                             if e.get("session") == mover], "the copy under test wrote the move")
        self.compare("alpha", "beta", case="move: retired where it was")
        b = self.members.bindings(mover)
        self.assertEqual([x["project"] for x in b["current"]], [self.project("beta").id], b)
        self.assertEqual([(x["project"], x["reason"]) for x in b["previous"]],
                         [(self.project("alpha").id, "moved")], b)
        self.assertIn(stay, [m.session for m in self.members.members(self.project("alpha"))])

    def test_a_hand_off(self):
        old = self.session("worker")
        self.session("other")
        self.cli("list")
        self.compare("alpha", case="before the hand-off")
        self.end(old)
        job = str(uuidlib.uuid4())
        self.handoff_transcript(old, job)
        self.session("worker-bg", sid=job, source="derived")
        self.cli("list")
        written = [(e["kind"], e.get("reason"), e.get("to")) for e in sminos.log_read(self.project("alpha"))
                   if e.get("session") == old and e["kind"] == "retired"]
        self.assertEqual([w[1:] for w in written], [("continued", job)], "the copy under test wrote the hand-off")
        self.compare("alpha", case="hand-off")
        info = self.members.logs.info(self.project("alpha").home)
        self.assertEqual(info[job]["continues"], old, "the job continues the session")

    def test_a_restart_over_the_store(self):
        a = self.session("ann")
        b = self.session("bob")
        c = self.session("cy")
        self.cli("list")
        self.assertEqual(self.cli("charge", "ann", "the plan", session=a)[0], 0)
        self.assertEqual(self.cli("status", "bob", "busy with it", session=b)[0], 0)
        self.end(c)
        self.cli("list")
        self.record(b, "bobby")
        self.cli("list")
        # A daemon started now: its projection built from the files alone.
        self.compare("alpha", members=M.Members(M.Logs(os.environ["SMINOS_HOME"])), case="restart over the store")
        self.compare("alpha", case="kept from facts across the same writes")

    def seat(self, alias, sid=""):
        if self.older:
            # The old CLI itself must write the store in the compatibility cases.
            args = ("--session", sid) if sid else ()
            code, out = self.cli("seat", "add", "g", alias, *args)
            self.assertEqual(code, 0, out)
        else:
            seed_seat("g", alias, session=sid, cwd=self.repos["alpha"])

    def test_a_seat_a_fork_and_a_thread(self):
        if self.VERSION == "1.27.10":
            self.skipTest("the seat verbs of this code")
        a = self.session("w1")
        fork = self.session("forked")
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "internal"), exist_ok=True)
        open(os.path.join(os.environ["SMINOS_HOME"], "internal", str(self.procs[fork].pid)), "w").close()
        self.seat("worker", a)
        self.seat("spare")
        self.cli("list")
        self.compare("alpha", case="a seat, a vacant seat and a fork")
        mine = self.members.view(self.project("alpha"))
        self.assertNotIn(fork, [m.session for m in mine.members])
        self.assertIn("spare", [r.alias for r in mine.rows])
        self.assertIn(a, [m.session for m in mine.members if m.seat])
        b = self.members.bindings(a)
        self.assertEqual((b["seat"] or {}).get("alias"), "worker", b)
        self.assertEqual(b["seat"]["project"], self.project("alpha").id)

    def test_a_seat_handed_off(self):
        if self.VERSION == "1.27.10":
            self.skipTest("the seat verbs of this code")
        old = self.session("w")
        self.seat("worker", old)
        self.cli("list")
        seat = self.members.bindings(old)["seat"]
        self.assertEqual(seat["alias"], "worker")
        self.end(old)
        job = str(uuidlib.uuid4())
        self.handoff_transcript(old, job)
        self.session("w-bg", sid=job, source="derived")
        self.cli("list")
        self.compare("alpha", case="a seat handed off")
        now, before = self.members.bindings(job), self.members.bindings(old)
        self.assertEqual((now["seat"] or {}).get("seat"), seat["seat"], "the job holds the seat now")
        self.assertEqual([(x["project"], x["reason"], x["to"]) for x in before["previous"]],
                         [(self.project("alpha").id, "continued", job)], before)
        self.assertIsNone(before["seat"])


class GoldenQueuedAndLate(Golden):
    """The cases that need no older copy: an append that waits for its writer's head, and another machine's
    sender whose notification arrives after its upload."""

    test_a_session_moves_between_projects = test_a_hand_off = test_a_restart_over_the_store = None
    test_a_seat_a_fork_and_a_thread = test_a_seat_handed_off = None

    def test_appends_queued_for_their_writer_head(self):
        """The writer that waits for its head is the machine's operator writer (`<name>/human`; a session's
        `joined` never waits: waits_for_head, test_heads.py). A person's status and charge lines for a member,
        said while the enrolment is new, wait in `queued/`, in no log file: view_of and the projection both
        leave them out. The endpoint's `have` releases them above the head with the ts they were said at,
        after later appends of others: a late append, folded into its member's row alone."""
        import sminos_hublog as hublog
        import sminos_rl10 as rl10
        welcome = {"t": "welcome", "protocol": {"major": 1, "minor": 0}, "build": "b",   # test_heads.Rl10's
                   "identity": {"org": "org-1", "hub": "http://127.0.0.1:9", "name": "testhost", "former": [],
                                "ref": "machine-ref-1", "enrolled": "2026-10-28T01:00:00.000Z"}}
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"), exist_ok=True)
        rl10._SAID.update(find=None, revoked=None)
        sminos.forget_caches()
        p = sminos.make_project("6e000004-0000-4000-8000-000000000001", "work", "", "",
                                {"url": "http://127.0.0.1:9", "org": "org-1"})
        sminos.project_path(p, "log")
        far = "6e000001-0000-4000-8000-0000000000e1"
        sminos.log_append(p, "otherhost/" + far, "joined", session=far, alias="far", name_source="user",
                          machine="otherhost", cwd="/w", session_kind="interactive")
        rl10.welcomed(welcome)
        human = "testhost/human"
        waiting = [sminos.log_append(p, human, "status", session=far, text="said while it waits"),
                   sminos.log_append(p, human, "in-charge", session=far, source="set", text="the plan")]
        self.assertEqual([e["seq"] for e in waiting], [None, None], "the operator writer waits for its head")
        self.assertTrue(os.path.exists(sminos.queued_path(p, human)))
        time.sleep(0.01)
        sminos.log_append(p, "otherhost/" + far, "status", session=far, text="its own, later")

        def same(case):
            sminos.forget_caches()
            theirs = sminos.view_of(p, titles=False)
            mine = self.members.view(p, fresh=True)
            self.assertEqual(M.differences(theirs, mine, info=True), [], case)
            COUNT["comparisons"] += 1
            COUNT["cases"].append("current " + case)
            return mine
        mine = same("operator appends waiting for their writer's head")
        self.assertEqual([(m.charge_source, m.status) for m in mine.members if m.session == far],
                         [("name", "its own, later")], "no file holds the set charge or the person's status yet")
        hublog.HubLog(p, {"key": None, "machine": "testhost"}).on_have({"have": {}})
        released = [e for e in sminos.log_read(p) if e["writer"] == human]
        self.assertEqual([(e["seq"], e["ts"]) for e in released], [(1, waiting[0]["ts"]), (2, waiting[1]["ts"])],
                         "released above the head, at the ts they were said at")
        mine = same("operator appends released above their writer's head")
        self.assertEqual([(m.charge, m.status) for m in mine.members if m.session == far],
                         [("the plan", "its own, later")])

    def test_a_sender_whose_notification_arrives_after_its_upload(self):
        self.session("ann")
        self.cli("list")
        p = self.project("alpha")
        self.members.view(p, fresh=True)
        remote = str(uuidlib.uuid4())
        writer = "otherhost/" + remote
        path = os.path.join(p.home, "log", writer.replace("/", ".") + ".jsonl")
        early = "2026-01-01T00:00:00.000Z"
        joined = {"ts": early, "writer": writer, "seq": 1, "kind": "joined", "session": remote, "alias": "far",
                  "machine": "otherhost", "cwd": "/elsewhere"}
        say = {"ts": "2026-01-01T00:00:01.000Z", "writer": writer, "seq": 2, "kind": "say", "session": remote,
               "text": "hello"}
        # Its upload imported first, its join after (a later frame), the projection told of neither yet.
        with open(path, "w") as f:
            f.write(json.dumps(say) + "\n")
        stale = self.members.view(p)
        self.assertNotIn(remote, [m.session for m in stale.members])
        with open(path, "a") as f:
            f.write(json.dumps(joined) + "\n")
        self.members.logs.note(path)   # the notification, after both
        self.compare("alpha", case="a sender's join imported after its upload, told late")
        self.assertIn(remote, [m.session for m in self.members.members(p)])
        # Never told: an unannounced write (an older copy's) is folded by the coverage pass's sync.
        status = {"ts": "2026-01-01T00:00:02.000Z", "writer": writer, "seq": 3, "kind": "status", "session": remote,
                  "text": "far away"}
        with open(path, "a") as f:
            f.write(json.dumps(status) + "\n")
        self.members.logs.sync_all()
        sminos.forget_caches()
        self.assertEqual(M.differences(sminos.view_of(p, titles=False), self.members.view(p), info=True), [])
        COUNT["cases"].append("current a sender's write never announced, found by the pass")


class DaemonShadow(Golden):
    """A real `daemon run` (no endpoint, so no uplink): its member shadow compares the tick's views with the
    projection kept from the waiter's facts, through a join, a status, a move and a charge."""

    test_a_session_moves_between_projects = test_a_hand_off = test_a_restart_over_the_store = None
    test_a_seat_a_fork_and_a_thread = test_a_seat_handed_off = None

    def report(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")) as f:
                return json.load(f).get("members") or {}
        except (OSError, ValueError):
            return {}

    def wait_more(self, n, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            if self.report().get("compared", 0) >= n:
                return self.report()
            time.sleep(0.1)
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                tail = f.read()[-3000:]
        except OSError:
            tail = ""
        self.fail("the member shadow compared %s, not %d; daemon.log ends:\n%s" % (self.report(), n, tail))

    def test_the_shadow_agrees(self):
        a = self.session("ann")
        mover = self.session("mover")
        self.cli("list")
        self.cli("list", repo="beta")
        # The shadow runs beside today's tick, which M3 keeps selectable (SMINOS_DAEMON_LOOP=tick) until M7: on
        # the projection's loop there is no view_of to compare with.
        env = dict(os.environ, SMINOS_MEMBER_SHADOW_EVERY="0.3", SMINOS_SHADOW_EVERY="0.3", SMINOS_SWEEP_EVERY="2",
                   SMINOS_DAEMON_LOOP="tick")
        daemon = subprocess.Popen([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "daemon", "run",
                                   "--interval", "1"], env=env, cwd=self.home,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            seen = self.wait_more(1)["compared"]
            self.session("bob")
            seen = self.wait_more(seen + 1)["compared"]
            self.assertEqual(self.cli("status", "ann", "on it", session=a)[0], 0)
            seen = self.wait_more(seen + 1)["compared"]
            self.record(mover, "mover", "beta")
            seen = self.wait_more(seen + 2)["compared"]
            self.assertEqual(self.cli("charge", "ann", "the plan", session=a)[0], 0)
            got = self.wait_more(seen + 1)
            self.assertEqual(got.get("mismatches"), 0, got)
            out = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "daemon", "status"],
                                 env=env, capture_output=True, text=True, timeout=60).stdout
            self.assertIn("member shadow:", out)
            self.assertIn("0 mismatches", out.split("member shadow:")[1].split("\n")[0])
            COUNT["cases"].append("daemon run's shadow: %d views compared, 0 mismatches" % got["compared"])
        finally:
            daemon.terminate()
            try:
                daemon.wait(20)
            except subprocess.TimeoutExpired:
                daemon.kill()
                daemon.wait()


class Golden_1_27(Golden):
    VERSION = "1.27.10"


class Golden_1_51(Golden):
    VERSION = "1.51.0"


class Golden_1_95(Golden):
    VERSION = "1.95.7"


def tearDownModule():
    out = os.environ.get("GOLDEN_REPORT")
    if out:
        with open(out, "w") as f:
            json.dump(COUNT, f, indent=1)
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
