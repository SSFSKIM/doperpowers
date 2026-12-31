#!/usr/bin/env python3
"""The uplink on the projection's feed (sminos_feed), M4 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, on the
switched path: a real `daemon run` (SMINOS_WAITER_INJECT=1) whose uplink
takes its baseline and deltas, against endpoint_standin.py in this process.

- item 4's endpoint legs, each timed from its write: an own event to the
  endpoint, an engine record to presence, a transcript append to an open
  desk subscription, a bridge's prompt to its frame, an event imported from
  the endpoint to its recipient's inbox; and an older copy's nudge-only
  `say` (no poke) to the endpoint (the mixed-version leg);
- item 5's rebaseline: a gap in the feed (the inject hook's `feed-gap`)
  while a member departs and an upload is pending: the uplink takes a new
  baseline, withdraws the member, sends the upload, loses nothing;
- the uplink reconciles nothing across a backstop and a rebaseline (E1:
  reconciliation is `daemon run`'s alone), and runs no pass while quiet;
- item 9's upload window: the endpoint stops reading, the uplink says its
  window is full, `daemon run` is killed (its uplink ends with it), and the
  replacement uploads every event from the files.

Bounds asserted here are loose (a loaded machine runs the suite); the
figures each leg prints are the measurement. Hermetic: HOME, SMINOS_HOME and
MAWS_USER_DATA are temporary. Run: python3 -B sminos/tests/test_uplink_events.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock
import uuid as uuidlib

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sminos", "scripts")
CLI = os.path.join(SCRIPTS, "sminos")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="sme.", dir="/tmp"))   # short: socket paths are bounded
os.environ.update(HOME=os.path.join(BASE, "h"), SMINOS_HOME=os.path.join(BASE, "s"),
                  MAWS_USER_DATA=os.path.join(BASE, "m"), DAEMON_HOST="testhost", SMINOS_DERIVE_EVERY="0",
                  CLAUDE_CODE_TMPDIR=os.path.join(BASE, "tmp"))
for k in ("CLAUDE_CODE_SESSION_ID", "SMNS_INTERNAL", "DAEMON_HOME", "AGORA_HOME", "CLAUDE_CONFIG_DIR", "MAWS_LANE",
          "SMINOS_RL10", "SMNS_MEMBER", "XDG_CONFIG_HOME"):
    os.environ.pop(k, None)
os.makedirs(os.path.join(os.environ["HOME"], ".claude", "sessions"))
os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"), mode=0o700)
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)

import endpoint_standin  # noqa: E402
import fake_session  # noqa: E402
import sminos  # noqa: E402
import sminos_projection  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402

fake_session.READY_HOLD = 0.5
MEMBER = "mem-1"
SWEEP = 8   # s: daemon run's coverage pass, and so the uplink's backstop (min of it and LEAVE_STEP_MAX)
INBOX = os.path.join(HERE, "inbox_standin.py")


def wait_for(test, timeout=10.0, step=0.002):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = test()
        if got:
            return got
        time.sleep(step)
    return None


def spread(xs):
    """p50, p95 (nearest rank) and max of a leg, with the machine's 1-minute load: item 4's budgets are p95."""
    xs = sorted(xs)
    p95 = xs[max(0, -(-95 * len(xs) // 100) - 1)]
    return "p50 %.1f ms, p95 %.1f ms, max %.1f ms (n=%d, load %.1f)" % (
        1000 * xs[len(xs) // 2], 1000 * p95, 1000 * xs[-1], len(xs), os.getloadavg()[0])


class Machine(unittest.TestCase):
    """A machine cut over to the stand-in, one hub project, a live session
    with an inbox, and `daemon run` keeping the uplink."""

    FORMER = {}   # the identity's former names

    @classmethod
    def setUpClass(cls):
        cls.procs = []
        cls.addClassCleanup(cls.reap)
        cls.base = tempfile.mkdtemp(prefix="c", dir=BASE)
        cls.ep = endpoint_standin.Endpoint(os.path.join(os.environ["MAWS_USER_DATA"], "mawsd", "endpoint"),
                                           verdict="words")
        cls.ep.start()
        cls.addClassCleanup(cls.ep.stop)
        sminos.write_json(rl10.identity_path(), {
            "org": "org-1", "hub": "http://127.0.0.1:9", "name": "testhost", "former": cls.FORMER, "ref": "machine-ref-1",
            "enrolled": "2026-10-27T00:00:00.000Z", "cutover": "2026-10-27T00:00:01.000Z", "build": "b"}, mode=0o600)
        sminos.audience_module().keep_capabilities([])
        sminos.forget_caches()
        cls.root = os.path.join(cls.base, "hp")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main"]
        subprocess.run(git + ["init", "-q", cls.root], check=True)
        subprocess.run([CLI, "project", "init", "--name", "hubproj"], cwd=cls.root, check=True, capture_output=True)
        smns = os.path.join(cls.root, ".smns")
        with open(smns) as f:
            d = json.load(f)
        d["hub"] = {"url": "http://127.0.0.1:9", "org": "org-1"}
        with open(smns, "w") as f:
            json.dump(d, f, indent=2)
        cls.pid = d["project"]
        cls.sid = cls.session("m", inbox=True)
        cls.fake = fake_session.FakeSession(os.environ["HOME"], os.environ["SMINOS_HOME"], cls.sid)
        cls.fake.user_row("hello", post=False)
        cls.start_daemon()

    @classmethod
    def reap(cls):
        for p in reversed(cls.procs):
            if p.poll() is None:
                p.terminate()
        for p in cls.procs:
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

    @classmethod
    def spawn(cls, argv, **kw):
        p = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        cls.procs.append(p)
        return p

    @classmethod
    def session(cls, name, inbox=False):
        """A live session in the hub project: a holder process and its engine record (and an inbox)."""
        sid = str(uuidlib.uuid4())
        holder = cls.spawn(["sleep", "3600"])
        rec = {"pid": holder.pid, "sessionId": sid, "cwd": cls.root, "kind": "interactive", "name": name,
               "nameSource": "derived", "status": "idle"}
        if inbox:
            sock = os.path.join(cls.base, "%s.sock" % name)
            received = sock + ".received"
            open(received, "a").close()
            cls.spawn([sys.executable, "-B", INBOX, sock, received])
            wait_for(lambda: sminos.socket_ok(sock), 10, 0.02)
            rec["messagingSocketPath"] = sock
            cls.inbox = received
        cls.holders = getattr(cls, "holders", {})
        cls.holders[sid] = (holder, rec)
        cls.write_record(sid)
        return sid

    @classmethod
    def write_record(cls, sid, **fields):
        holder, rec = cls.holders[sid]
        rec.update(fields)
        path = os.path.join(os.environ["HOME"], ".claude", "sessions", "%d.json" % holder.pid)
        with open(path + ".tmp", "w") as f:
            json.dump(rec, f)
        os.replace(path + ".tmp", path)

    @classmethod
    def start_daemon(cls):
        before = len(cls.ep.hellos)
        env = dict(os.environ, SMINOS_WAITER_INJECT="1", SMINOS_SWEEP_EVERY=str(SWEEP))
        cls.daemon = cls.spawn([CLI, "daemon", "run", "--interval", "1"], env=env)
        ok = wait_for(lambda: len(cls.ep.hellos) > before and cls.presence_of(cls.sid), 60, 0.05)
        assert ok, "the uplink connected and said the session's presence: %s" % cls.log()

    @classmethod
    def log(cls):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return f.read()[-4000:]
        except OSError:
            return ""

    @classmethod
    def messages(cls):
        return [f["message"] for f in cls.ep.frames("session")]

    @classmethod
    def presence_of(cls, sid, after=0):
        return [m["body"] for m in cls.messages()[after:] if m["kind"] == "presence" and m["session"] == sid]

    @staticmethod
    def status():
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "uplink-status.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def uploaded(self, text):
        return any(text in json.dumps(f) for f in self.ep.frames("events"))

    def project(self):
        sminos.forget_caches()
        return sminos.known_project(self.pid)

    def hub_last(self):
        """The hub writer's last seq here (the legs' arrivals continue it, whichever ran first)."""
        try:
            with open(sminos.writer_path(self.project(), "hub/" + MEMBER)) as f:
                return sum(1 for line in f if line.strip())
        except FileNotFoundError:
            return 0

    def append(self, sid, text):
        """An own event, written and poked as this copy's `_append` writes one."""
        e = {"kind": "say", "session": sid, "from": "s-" + sid[:4], "to": [], "text": text}
        return sminos._append(self.project(), sminos.writer_id(sid), [e])


class Legs(Machine):

    def test_a_own_event_to_the_endpoint(self):
        times = []
        for i in range(20):
            text = "own %d %s" % (i, uuidlib.uuid4().hex)
            t0 = time.monotonic()
            self.append(self.sid, text)
            self.assertTrue(wait_for(lambda: self.uploaded(text), 10), self.log())
            times.append(time.monotonic() - t0)
        print("own event → endpoint: %s" % spread(times), file=sys.stderr)
        self.assertLess(sorted(times)[len(times) // 2], 1.0)

    def test_b_engine_record_to_presence(self):
        times = []
        for i, status in enumerate(["busy", "idle"] * 10):
            count = len(self.messages())
            t0 = time.monotonic()
            self.write_record(self.sid, status=status)
            got = wait_for(lambda: any((p.get("record") or {}).get("status") == status
                                       for p in self.presence_of(self.sid, count)), 10)
            self.assertTrue(got, self.log())
            times.append(time.monotonic() - t0)
        print("engine record → presence: %s" % spread(times), file=sys.stderr)
        self.assertLess(sorted(times)[len(times) // 2], 1.0)

    def test_c_transcript_append_to_an_open_subscription(self):
        sub = base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode()
        self.ep.send({"t": "subscribe", "project": self.pid, "session": self.sid, "agentId": None, "sub": sub})

        def of_sub():
            return [m for m in self.messages() if m.get("sub") == sub]
        self.assertTrue(wait_for(lambda: of_sub(), 10), "the subscription's snapshot: %s" % self.log())
        times = []
        for i in range(20):
            text = "row %d %s" % (i, uuidlib.uuid4().hex)
            t0 = time.monotonic()
            self.fake.user_row(text, post=False)
            self.assertTrue(wait_for(lambda: any(text in json.dumps(m) for m in of_sub()), 10), self.log())
            times.append(time.monotonic() - t0)
        self.ep.send({"t": "unsubscribe", "project": self.pid, "sub": sub})
        print("transcript append → desk subscription: %s" % spread(times), file=sys.stderr)
        self.assertLess(sorted(times)[len(times) // 2], 1.0)

    def test_d_prompt_to_its_frame(self):
        count = len(self.messages())
        self.fake.start_bridge(real=True)
        self.addCleanup(self.fake.stop_bridge)
        self.assertTrue(wait_for(lambda: any(p.get("bridge") for p in self.presence_of(self.sid, count)), 10),
                        self.log())
        times = []
        for i in range(20):
            rid = "toolu_%02d" % i
            t0 = time.monotonic()
            self.fake.post([{"type": "raised", "request": rid, "tool": "Bash", "input": {"command": "ls"},
                             "agentId": None, "t": int(time.time() * 1000)}])
            self.assertTrue(wait_for(lambda: any(m["kind"] == "raised" and m["body"].get("request") == rid
                                                 for m in self.messages()), 10), self.log())
            times.append(time.monotonic() - t0)
            self.fake.post([{"type": "settled", "request": rid, "winner": "terminal", "outcome": "allow",
                             "by": "terminal", "t": int(time.time() * 1000)}])
        print("prompt, bridge → frame: %s" % spread(times), file=sys.stderr)
        self.assertLess(sorted(times)[len(times) // 2], 1.0)

    def test_e_inbound_import_to_the_inbox(self):
        times, last = [], self.hub_last()
        for i in range(20):
            text = "from the web %d %s" % (i, uuidlib.uuid4().hex)
            ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
            e = {"ts": ts, "writer": "hub/" + MEMBER, "seq": last + 1 + i, "kind": "human", "from": "human",
                 "member": MEMBER, "to": [{"session": self.sid, "alias": "m"}], "text": text, "created": ts}
            t0 = time.monotonic()
            self.ep.events(self.pid, [self.ep.arriving(e, signer={"kind": "device", "member": MEMBER,
                                                                  "device": "dev-1", "keyId": "k-dev-1"})])

            def arrived():
                with open(self.inbox, "rb") as f:
                    return text.encode() in f.read()
            self.assertTrue(wait_for(arrived, 10), self.log())
            times.append(time.monotonic() - t0)
        print("inbound, endpoint → inbox: %s" % spread(times), file=sys.stderr)
        self.assertLess(sorted(times)[len(times) // 2], 1.0)

    def test_e2_a_hot_long_log_is_never_read_whole_by_the_words_pass(self):
        """E3, item 3's uplink share: on a log thousands of events long, each inbound event's words and reach
        reads come from the member layer's addressed index (ProjectedLog), never the whole log."""
        writer = sminos.writer_id(self.sid)
        filler = [{"kind": "say", "session": self.sid, "from": "s", "to": [], "text": "history %d" % i}
                  for i in range(3000)]
        sminos._append(self.project(), writer, filler)
        self.assertTrue(wait_for(lambda: self.uploaded("history 2999"), 30), self.log())
        time.sleep(1.5)   # STATUS_EVERY: the status says the reads so far
        before = (self.status().get("logs") or {}).get("whole")
        self.assertIsNotNone(before, "the uplink's words index says its reads: %s" % self.status())
        asks = (self.status().get("figures") or {}).get("reacts", 0)
        last = self.hub_last()
        for i in range(10):
            text = "hot %d %s" % (i, uuidlib.uuid4().hex)
            ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
            e = {"ts": ts, "writer": "hub/" + MEMBER, "seq": last + 1 + i, "kind": "human", "from": "human",
                 "member": MEMBER, "to": [{"session": self.sid, "alias": "m"}], "text": text, "created": ts}
            self.ep.events(self.pid, [self.ep.arriving(e, signer={"kind": "device", "member": MEMBER,
                                                                  "device": "dev-1", "keyId": "k-dev-1"})])

            def arrived():
                with open(self.inbox, "rb") as f:
                    return text.encode() in f.read()
            self.assertTrue(wait_for(arrived, 10), self.log())
        time.sleep(1.5)
        s = self.status()
        self.assertGreater(s["figures"]["reacts"], asks)
        self.assertEqual(s["logs"]["whole"], before, "a words or reach pass read the hot log whole: %s" % s)

    def test_f_an_older_copys_nudge_only_say_reaches_the_endpoint(self):
        """item 6 and M4's carried decision: an older copy writes no poke; its say is a line appended to a writer
        file that exists and a touch of daemon/nudge. daemon run's writer pass finds it, its feed tells the uplink,
        and the uplink uploads it: no wait for the coverage pass."""
        self.append(self.sid, "made the writer's file")
        project = self.project()
        writer = sminos.writer_id(self.sid)
        path = sminos.writer_path(project, writer)
        nudge = os.path.join(os.environ["SMINOS_HOME"], "daemon", "nudge")
        self.assertTrue(wait_for(lambda: self.uploaded("made the writer's file"), 10))
        times = []
        for i in range(5):
            with open(path) as f:
                seq = sum(1 for line in f if line.strip()) + 1
            text = "older %d %s" % (i, uuidlib.uuid4().hex)
            e = {"ts": sminos.now(), "writer": writer, "seq": seq, "kind": "say", "session": self.sid,
                 "from": "s-m", "to": [], "text": text}
            t0 = time.monotonic()
            with open(path, "a") as f:
                f.write(json.dumps(e) + "\n")
            with open(nudge, "a"):
                pass
            os.utime(nudge)
            self.assertTrue(wait_for(lambda: self.uploaded(text), SWEEP + 10), self.log())
            times.append(time.monotonic() - t0)
            time.sleep(0.6)   # past the writer pass's spacing (NUDGE_PASS_MIN): each its own pass
        print("an older copy's nudge-only say → endpoint: %s" % spread(times), file=sys.stderr)
        self.assertLess(max(times), 2.0, "a nudge's writer pass, not a coverage pass")

    def test_g_a_feed_gap_while_a_member_departs_and_an_upload_waits(self):
        """item 5's E8 case: the RL10 connection stays up; the feed loses what it said for a while (a member's
        departure, an own event's touch); the next message is a gap, the uplink takes a new baseline, withdraws
        the member, and sends the upload."""
        other = self.session("leaver")
        self.assertTrue(wait_for(lambda: any(f.get("session") == other and not f.get("gone")
                                             for f in self.ep.frames("member")), 15), self.log())
        rebases = self.status().get("figures", {}).get("rebases", 0)
        fanouts = self.status().get("figures", {}).get("fan-outs", 0)
        backstops = self.status().get("figures", {}).get("backstops", 0)
        conns = len(self.ep.hellos)
        sminos_projection.send_inject("feed-gap", seconds=3)
        time.sleep(0.3)
        holder, _ = self.holders[other]
        subprocess.run([CLI, "retire", other[:8], "--owner-unknown"], cwd=self.root, capture_output=True,
                       env=dict(os.environ))
        holder.terminate()
        holder.wait(10)
        text = "during the gap %s" % uuidlib.uuid4().hex
        self.append(self.sid, text)
        time.sleep(3.2)
        # Nothing specific told the uplink while the feed was lost; `retire`'s bare nudge may fan out (no fact
        # came beside it), which sends the upload too, and so does the backstop (every SWEEP here), whose phase
        # the tests before this one set: either may fall in these 3.2 s.
        figures = self.status().get("figures", {})
        self.assertFalse(self.uploaded(text) and not figures.get("rebases", 0) > rebases
                         and not figures.get("fan-outs", 0) > fanouts and not figures.get("backstops", 0) > backstops,
                         "nothing told the uplink while the feed was lost")
        self.write_record(self.sid, status="busy")   # the next message: a gap
        self.assertTrue(wait_for(lambda: self.status().get("figures", {}).get("rebases", 0) > rebases, 10),
                        "a new baseline: %s" % self.log())
        self.assertTrue(wait_for(lambda: self.uploaded(text), 10), "the pending upload sent: %s" % self.log())
        self.assertTrue(wait_for(lambda: any(f.get("session") == other and f.get("gone")
                                             for f in self.ep.frames("member")), 10),
                        "the departed member withdrawn: %s" % self.log())
        self.assertEqual(len(self.ep.hellos), conns, "on the same connection")
        self.write_record(self.sid, status="idle")

    def test_h_no_reconciliation_across_a_backstop_and_a_rebaseline_and_no_pass_while_quiet(self):
        """E1: the uplink reconciles nothing, at its backstop (every SWEEP here) or a new baseline."""
        before = self.status()
        sminos_projection.send_inject("feed-gap", seconds=0.1)
        time.sleep(0.3)
        self.write_record(self.sid, status="busy")
        self.assertTrue(wait_for(lambda: self.status().get("figures", {}).get("rebases", 0)
                                 > before.get("figures", {}).get("rebases", 0), 10), self.log())
        self.assertTrue(wait_for(lambda: self.status().get("figures", {}).get("backstops", 0)
                                 > before.get("figures", {}).get("backstops", 0), SWEEP + 70), self.log())
        self.write_record(self.sid, status="idle")
        s = self.status()
        self.assertEqual(s["mode"], "provider")
        self.assertEqual(s["reconciles"], 0, "the uplink called view_of: %s" % s)
        # Quiet: a few seconds with nothing written, past any backstop, runs almost nothing.
        wait_for(lambda: False, 1.0)
        a = self.status().get("figures", {}).get("reacts", 0)
        time.sleep(3.0)
        b = self.status().get("figures", {}).get("reacts", 0)
        print("reacts in 3 s quiet: %d" % (b - a), file=sys.stderr)
        self.assertLess(b - a, 15, "a quiet uplink waits for facts (a 0.25 s poll would be 12+)")


class Nudges(unittest.TestCase):
    """A nudge is no fan-out while a specific fact accounts for it (the uplink's `nudged`, `nudge_due`)."""

    def link(self):
        import sminos_uplink as uplink
        link = uplink.Link.__new__(uplink.Link)
        link.want = uplink.Wants()
        link.opened = {"p1", "p2"}
        link.figures = __import__("collections").Counter()
        link.fates = uplink.sminos.fate_module().Book(lambda line: None)
        link.nudge_at, link.specific_at, link.fanout_at = None, -1e9, -1e9
        link.unlisted, link.synced_at = {}, {}
        link.words_index, link.serves_channels = None, False
        return link, uplink

    def test_a_project_nudge_is_that_projects_passes(self):
        link, _ = self.link()
        link.nudged("p1")
        self.assertEqual((link.want.projects, link.want.words, link.want.scan), ({"p1"}, {"p1"}, False))
        link.nudged("p9")
        self.assertTrue(link.want.scan, "a project not open here is opened by a scan")
        self.assertIsNone(link.nudge_due(time.monotonic()))

    def test_a_nudge_a_specific_fact_accounts_for_is_no_fan_out(self):
        link, uplink = self.link()
        link.touched({"cls": "log", "project": "p1", "path": "projects/p1/log/w.jsonl"})
        link.nudged(None)
        self.assertIsNone(link.nudge_due(time.monotonic()), "a fact just before it")
        link, uplink = self.link()
        link.nudged(None)
        self.assertIsNotNone(link.nudge_due(time.monotonic()))
        link.touched({"cls": "thread", "project": None, "path": "threads/x.json"})
        self.assertIsNone(link.nudge_due(time.monotonic()), "a fact just after it")

    def test_an_unaccounted_burst_is_one_fan_out_at_most_every_second(self):
        link, uplink = self.link()
        t0 = time.monotonic()
        for _ in range(10):
            link.nudged(None)
        due = link.nudge_due(t0)
        self.assertGreaterEqual(due, t0 + uplink.NUDGE_QUIET - 0.01)
        link.nudge_at, link.fanout_at = None, due   # react's fan-out
        link.nudged(None)
        self.assertGreaterEqual(link.nudge_due(due), due + uplink.FANOUT_EVERY)


class FormerName(Machine):
    """E1 on every fed path (the high review): a machine with a former name opens its projects without the
    former-name rejoin (daemon run's), and an ordinary hub project nobody joined from here has its machine
    presence drawn from an explicit empty map, never a view."""

    FORMER = {"oldhost": ["0f000000-0000-4000-8000-0000000000aa"]}

    def test_an_empty_hub_project_and_a_former_name_reconcile_nothing_in_the_uplink(self):
        root = os.path.join(self.base, "empty")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main"]
        subprocess.run(git + ["init", "-q", root], check=True)
        subprocess.run([CLI, "project", "init", "--name", "emptyproj"], cwd=root, check=True, capture_output=True)
        smns = os.path.join(root, ".smns")
        with open(smns) as f:
            d = json.load(f)
        d["hub"] = {"url": "http://127.0.0.1:9", "org": "org-1"}
        with open(smns, "w") as f:
            json.dump(d, f, indent=2)
        sminos.nudge_daemon()   # a bare nudge: the registration is in scope too, and a fan-out scans
        self.assertTrue(wait_for(lambda: any(f.get("project") == d["project"] for f in self.ep.frames("hello")), 30),
                        self.log())
        time.sleep(1.5)   # STATUS_EVERY
        s = self.status()
        self.assertEqual(s["reconciles"], 0, "the uplink read a view: %s" % s)


class Units(unittest.TestCase):
    """The high review's findings on the uplink's own bookkeeping (M4), each on a Link with no connection."""

    def link(self):
        import sminos_uplink as uplink
        link = uplink.Link.__new__(uplink.Link)
        link.want = uplink.Wants()
        link.figures = __import__("collections").Counter()
        link.fates = uplink.sminos.fate_module().Book(lambda line: None)
        link.sync_asked, link.synced_at, link.unlisted = {}, {}, {}
        asked = []
        link.feed = types.SimpleNamespace(mode="provider", sync=lambda pid: asked.append(pid) or "s%d" % len(asked))
        return link, uplink, asked

    def test_a_syncs_answer_holds_for_the_sessions_it_was_asked_for_and_once(self):
        link, _, asked = self.link()
        p = types.SimpleNamespace(id="p1", home=tempfile.mkdtemp(prefix="p", dir=BASE))
        os.makedirs(os.path.join(p.home, "log"))
        self.assertFalse(link.ask_sync(p, {"a"}))
        self.assertEqual(asked, ["p1"])
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]   # its answer (take_feed)
        self.assertFalse(link.ask_sync(p, {"b"}), "another session's miss is not answered by a's read")
        self.assertEqual(len(asked), 2, "a fresh read is asked for it")
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]
        self.assertTrue(link.ask_sync(p, {"b"}))
        self.assertFalse(link.ask_sync(p, {"b"}), "spent by the check it answered")


    def test_a_delivery_record_that_moved_wants_its_projects_words(self):
        link, uplink, _ = self.link()
        link.specific_at, link.words_index, link.serves_channels = -1e9, None, False
        link.touched({"cls": "delivered", "project": "c1", "path": "projects/c1/delivered"})
        self.assertEqual(link.want.words, {"c1"})


    def test_on_inotify_a_desk_subscriptions_transcript_is_watched_by_its_directory(self):
        import sminos_uplink as uplink
        told = []
        watch = uplink.Watch(None, lambda kind, path: told.append((kind, path)))
        watch.w.close()

        class Inotify:
            files_need_watch = False

            def __init__(self):
                self.dirs, self.rounds = set(), [
                    [("file", "/t/a.jsonl", "write"), ("file", "/t/other.jsonl", "write")],
                    [("dir", "/t", "a.jsonl")]]

            def watch_dir(self, path):
                self.dirs.add(path)

            def watch_file(self, path):
                raise AssertionError("a no-op on inotify: never relied on")

            def watching(self, path):
                return path in self.dirs

            def unwatch(self, path):
                self.dirs.discard(path)

            def wait(self, timeout=None):
                if not self.rounds:
                    watch.closing = True
                    return []
                return self.rounds.pop(0)

            def close(self):
                pass
        watch.w = Inotify()
        watch.wanted = {"/t/a.jsonl"}
        watch.run()
        self.assertEqual(watch.w.dirs, {"/t"})
        self.assertEqual(told, [("file", "/t/a.jsonl"), ("file", "/t/a.jsonl")],
                         "an append to the wanted file, and its replacement by name; never another file")


    def passes_link(self):
        """A Link whose react_passes runs on stubs: nothing open, the plane's tick a no-op."""
        link, uplink, _ = self.link()
        link.owed, link.deferred_now, link.opened, link.members_unsent = {}, set(), set(), set()
        link.publish_members = link.complete_transitions = lambda *a: None
        link.post_session = link.relay_requests = link.relay_rpcs = lambda *a, **k: None
        link.open_projects = lambda: {}
        link.next_confirm, link.failing, link.plane_failing = float("inf"), "", ""
        link.revoked_due = link.restating = False
        link.warm_owed, link.words_due = False, False
        link.socks = lambda: {}
        link.words_pass = link.ask_presses = lambda *a, **k: None
        link.plane = types.SimpleNamespace(warmer=types.SimpleNamespace(next_round=None),
                                           tick_fed=lambda *a, **k: None)
        return link, uplink

    def test_a_machine_or_policy_change_behind_a_full_member_lane_stays_owed(self):
        link, uplink = self.passes_link()
        link.members_unsent = {"s"}
        w, ran = uplink.Wants(), set()
        w.machine = w.checkouts = True
        link.react_passes(w, ran)
        self.assertIn(("machine",), link.owed)
        self.assertIn(("checkouts",), link.owed)
        link.want = uplink.Wants()
        link.rerun(("machine",))
        link.rerun(("checkouts",))
        self.assertTrue(link.want.machine and link.want.checkouts)
        # The lane drained: the pass that runs them retires the debt (react's finally pops what ran).
        link.members_unsent = set()
        presented = []
        link.sync_policy = lambda: None
        link.machine_presence = lambda mono: presented.append(mono)
        w, ran, link.deferred_now = link.want, set(), set()
        link.react_passes(w, ran)
        for scope in ran - link.deferred_now:
            link.owed.pop(scope, None)
        self.assertEqual(len(presented), 1)
        self.assertNotIn(("machine",), link.owed)
        self.assertNotIn(("checkouts",), link.owed)

    def test_a_whole_pass_that_ran_clears_a_failed_ones_debt(self):
        link, uplink = self.passes_link()
        link.owed[("passes",)] = {"tries": 1, "at": 0.0}
        link.member_known = {}
        link.scan_now = lambda: None
        link.next_checkouts = 0.0
        w, ran = uplink.Wants(), set()
        w.everything()
        with mock.patch.object(uplink.sminos, "known_logs", return_value=[]):
            link.react_passes(w, ran)
        self.assertEqual((link.failing, link.plane_failing), ("", ""))
        self.assertIn(("passes",), ran - link.deferred_now, "react's finally takes it as run")


    def waiting_link(self):
        link, uplink, _ = self.link()
        link.generation, link.next_backstop, link.owed, link.asks = 1, time.monotonic() + 60, {}, {}
        link.request_retry, link.words_kept, link.ask_retry, link.move_asks = {}, {}, {}, {}
        link.warm_owed, link.nudge_at, link.status_said = False, None, None
        link.next_confirm = time.time() + 3600
        link.plane = types.SimpleNamespace(subs={}, warmer=types.SimpleNamespace(round=None, next_round=None),
                                           bridges=types.SimpleNamespace(due=lambda mono, evidence=(): ((), None)))
        link.requests = types.SimpleNamespace(retry_at={}, followed=set(), readers=set(), holding={}, stale=set())
        link.rpcs = types.SimpleNamespace(next_due=lambda: None, clock=time.time, evidence=lambda: ())
        link.followups = 0
        return link, uplink

    def test_what_a_react_asked_for_runs_at_once_and_never_spins(self):
        link, uplink = self.waiting_link()
        self.assertGreater(link.wait_for(), 1.0, "nothing asked: the next deadline")
        link.want.scan = True   # a withheld upload's scan_soon, during the react
        waits = [link.wait_for() for _ in range(uplink.FOLLOWUPS + 2)]
        self.assertEqual(waits[:uplink.FOLLOWUPS], [0.0] * uplink.FOLLOWUPS)
        self.assertEqual(waits[-1], uplink.RETRY_FIRST, "a pass that keeps asking for itself waits")

    def test_an_rpc_due_in_a_second_is_waited_for_a_second(self):
        link, _ = self.waiting_link()
        link.rpcs.next_due = lambda: time.time() + 1.0   # the RPCs' clock is wall time
        self.assertLess(link.wait_for(), 1.5)

    def test_a_requests_interval_and_a_kept_words_end_are_waited_for_then_asked_once(self):
        link, uplink = self.waiting_link()
        link.request_retry[("c1", "w", 1)] = time.monotonic() + 0.7
        self.assertLess(link.wait_for(), 1.0)
        link.request_retry[("c1", "w", 1)] = time.monotonic() - 0.1
        link.words_kept[("c1", "t", "w", 2)] = time.monotonic() + 0.3
        self.assertEqual(link.wait_for(), 0.0, "fell due")


    def test_a_push_held_back_is_asked_about_again_at_an_interval(self):
        """Its answer would be held back alike and the ask made again at the endpoint's speed."""
        link, uplink = self.waiting_link()
        link.ask_waits, link.upload_soon = {}, lambda pid: None
        held = {"key": ("p1", "s1", "w"), "project": types.SimpleNamespace(id="p1"),
                "event": {"writer": "w", "seq": 1}}
        waits = []
        for _ in range(5):
            link.answered(held, "held:20 messages wait unread in it")
            waits.append(round(link.ask_retry[held["key"]] - time.monotonic()))
        self.assertEqual(waits, [5, 10, 20, 40, 40])
        link.ask_retry[held["key"]] = time.monotonic() + 0.2
        self.assertLess(link.wait_for(), 0.3)
        self.assertFalse(link.ask_delayed(held["key"], {"writer": "w", "seq": 2}, time.monotonic()),
                         "the next head doesn't inherit its predecessor's deadline")
        self.assertEqual(link.ask_waits, {}, "the next hold begins again")
        link.answered(held, "sent")

    def test_a_write_in_a_channel_this_machine_left_asks_a_scan(self):
        import sminos
        link, uplink, _ = self.link()
        link.specific_at, link.words_index, link.serves_channels, link.opened = -1e9, None, True, {"p1"}
        cid = "0a0b0c0d-0000-8000-8000-000000000001"
        self.assertTrue(sminos.is_channel_id(cid))
        link.touched({"cls": "log", "project": "p1", "path": "projects/p1/log/w.jsonl"})
        self.assertFalse(link.want.scan, "an open project's append is its own passes")
        link.touched({"cls": "log", "project": cid, "path": "projects/%s/log/w.jsonl" % cid})
        self.assertTrue(link.want.scan)


    def test_an_audience_word_republishes_the_members_a_spawner_names(self):
        link, uplink, _ = self.link()
        link.complete_transitions = lambda *a: None
        link.frames = {"child": ((), {"origin": {"kind": "session"}}, {"origin": {"spawnerSession": "p"}})}
        with mock.patch.object(uplink.setters, "notice_before", return_value=None), \
                mock.patch.object(uplink.audience, "keep_audience", return_value=True):
            link.on_audience({"t": "audience", "session": "p"}, None)
        self.assertTrue(link.want.members)


    def test_a_pass_at_a_full_window_counts_its_deferral_without_drawing(self):
        link, uplink, _ = self.link()
        link.held_back = lambda hl: False
        link.log_lane = types.SimpleNamespace(queued=lambda: uplink.UPLOAD_AHEAD)
        told = []
        link.window_deferred = lambda pid, waiting=True: told.append(waiting)
        draws = []
        hl = types.SimpleNamespace(project=types.SimpleNamespace(id="p1"),
                                   next_upload=lambda *a: draws.append("draw"),
                                   undraw=lambda: draws.append("undraw"), owes_upload=lambda live=None: True)
        link.upload(hl)
        self.assertEqual((draws, told), ([], [True]), "the backlog is neither drawn nor put back to count it")


    def test_a_retained_draw_that_ended_is_drawn_afresh_and_a_spent_one_dropped_at_the_window(self):
        link, uplink, _ = self.link()
        link.held_back = lambda hl: False
        link.senders_before = lambda *a, **k: True
        link.channels = set()
        sent, told = [], []
        link.window_deferred = lambda pid, waiting=True: told.append(waiting)
        link.log_lane = types.SimpleNamespace(queued=lambda: uplink.UPLOAD_AHEAD if sent else 0,
                                              send=lambda frames, then=None: sent.extend(frames))
        frame = ({"t": "events", "project": "p1", "events": [{"writer": "m/s", "seq": 2}]}, {"m/s": 2})

        class Hl:
            project = types.SimpleNamespace(id="p1", name="p1")
            drawing = "suspended"   # the last pass's draw, at its last yield
            undrawn = 0

            def next_upload(self, live=None, state=None):
                if self.drawing == "suspended":
                    self.drawing = None
                    return None   # its StopIteration: what it held went
                return frame

            def owes_upload(self, live=None):
                return not sent   # seq 2 was appended after the draw began

            def undraw(self):
                self.undrawn += 1
                self.drawing = None

            def epoch(self, w):
                return 0

            def took(self, reach):
                pass
        hl = Hl()
        link.upload(hl)
        self.assertEqual(len(sent), 1, "seq 2 drawn afresh, not left for a later pass")
        self.assertEqual(told, [False])
        self.assertEqual(hl.undrawn, 1, "the window found nothing owed: the spent draw dropped")


    def test_an_unanswered_standalone_sync_returns_at_once_and_is_owed(self):
        link, uplink, _ = self.link()
        link.feed.mode = "standalone"
        link.owed, link.deferred_now = {}, set()
        takes = []
        link.take_feed = lambda: takes.append(1) or types.SimpleNamespace(synced=[])
        began = time.monotonic()
        self.assertFalse(link.sync_now(types.SimpleNamespace(id="p1", name="p1")))
        self.assertLess(time.monotonic() - began, 1.0)
        self.assertEqual(len(takes), 1, "no spin on the RL10 thread")
        self.assertIn(("project", "p1"), link.owed)


    def test_a_session_found_absent_is_looked_for_again_after_a_write_of_its_own(self):
        link, uplink, asked = self.link()
        link.members_sent, link.members_unsent, link.member_known = {}, set(), {}
        link.specific_at, link.words_index, link.serves_channels, link.opened = -1e9, None, False, {"p1"}
        link.plane = types.SimpleNamespace(member_rows={"p1": {}})
        link.publish_members = lambda mono: None
        p = types.SimpleNamespace(id="p1", home=tempfile.mkdtemp(prefix="p", dir=BASE))
        os.makedirs(os.path.join(p.home, "log"))
        sid = "6a000001-0000-4000-8000-000000000001"
        self.assertFalse(link.members_before(p, {sid}), "a miss waits for a fresh read")
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]   # answered: still not there
        self.assertTrue(link.members_before(p, {sid}))
        self.assertIn(("p1", sid), link.unlisted)
        self.assertTrue(link.members_before(p, {sid}), "no write since: the answer stands")
        link.touched({"cls": "log", "project": "p1", "path": "projects/p1/log/testhost.%s.jsonl" % sid})
        self.assertFalse(link.members_before(p, {sid}), "its own write (a join): looked for again")
        self.assertEqual(len(asked), 2)
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]
        self.assertTrue(link.members_before(p, {sid}))
        with open(os.path.join(p.home, "log", "testhost.%s.jsonl" % sid), "a") as f:
            f.write("{}\n")   # a join, no touch told of it yet
        self.assertFalse(link.members_before(p, {sid}), "its writer moved since the answer: looked for again")


    def test_an_expired_ask_behind_a_full_member_lane_is_dropped(self):
        link, uplink = self.passes_link()
        link.members_unsent = {"s"}
        link.asked, link.message_silent = {("c1", "t", "w"): "a1"}, set()
        link.asks = {"a1": {"deadline": time.monotonic() - 1, "key": ("c1", "t", "w"), "channel": True, "t": "words?",
                            "event": {"writer": "w", "seq": 1}, "project": types.SimpleNamespace(name="c1")}}
        w, ran = uplink.Wants(), set()
        w.words_all = True
        link.react_passes(w, ran)
        self.assertEqual(link.asks, {}, "its deadline would keep every wait at zero")
        self.assertIn(("words",), link.owed, "asked again once the lane has room")


    def test_a_standalone_import_is_delivered_once_from_a_fresh_read_and_nothing_kept_owed(self):
        link, uplink, _ = self.link()
        link.feed.mode = "standalone"
        link.owed, link.opened = {}, {"p1"}
        calls = []
        view = types.SimpleNamespace(events=[], members=[])
        link.feed.source = types.SimpleNamespace(
            step=lambda: calls.append("step"),
            p=types.SimpleNamespace(logs=types.SimpleNamespace(sync=lambda p: calls.append("sync") or True)),
            members=types.SimpleNamespace(drawn=lambda p, seats: calls.append("drawn") or view))
        hl = types.SimpleNamespace(project=types.SimpleNamespace(id="p1", name="p1"))
        link.imported = {"p1": hl}
        with mock.patch.object(uplink.daemon, "deliver_owed", lambda p, v: calls.append("deliver") or (0, [])), \
                mock.patch.object(uplink.sminos, "seats", return_value=[]), \
                mock.patch.object(uplink.sminos, "nudge_daemon", lambda *a: calls.append("nudge")):
            link.deliver_imports()
        self.assertEqual(calls, ["step", "sync", "drawn", "deliver", "nudge"],
                         "the import's append read by its files, delivered once, daemon run nudged")
        self.assertEqual(link.owed, {}, "retries are daemon run's")


    def test_a_negative_answer_is_bound_to_the_read_it_asked_for(self):
        link, uplink, asked = self.link()
        p = types.SimpleNamespace(id="p1", home=tempfile.mkdtemp(prefix="p", dir=BASE))
        os.makedirs(os.path.join(p.home, "log"))
        sid = "6a000002-0000-4000-8000-000000000002"
        self.assertFalse(link.ask_sync(p, {sid}))
        with open(os.path.join(p.home, "log", "testhost.%s.jsonl" % sid), "a") as f:
            f.write("{}\n")   # its join, written after the read was asked: the answer may predate it
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]   # the answer comes: not among the rows
        self.assertFalse(link.ask_sync(p, {sid}), "its writer moved since the ask: asked again")
        self.assertEqual(len(asked), 2)
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]
        self.assertTrue(link.ask_sync(p, {sid}), "unchanged since this ask: the answer stands")
        # A touch of its writer drops an answer not yet spent.
        self.assertFalse(link.ask_sync(p, {sid}))
        link.synced_at["p1"] = link.sync_asked.pop("p1")[2]
        link.specific_at, link.words_index, link.serves_channels, link.opened = -1e9, None, False, {"p1"}
        link.touched({"cls": "log", "project": "p1", "path": "projects/p1/log/testhost.%s.jsonl" % sid})
        self.assertFalse(link.ask_sync(p, {sid}), "a write told since: no longer an answer that it is absent")


    def test_a_scan_on_cached_checkouts_does_not_retire_a_checkouts_debt(self):
        link, uplink = self.passes_link()
        link.member_known, link.next_checkouts = {}, 1e18
        link.scan_now = lambda: None
        link.owed[("checkouts",)] = {"tries": 1, "at": time.monotonic() + 60}
        w, ran = uplink.Wants(), set()
        w.scan = True   # a registration moved: a scan, its checkouts as last read
        with mock.patch.object(uplink.sminos, "known_logs", return_value=[]):
            link.react_passes(w, ran)
        self.assertNotIn(("checkouts",), ran - link.deferred_now)
        self.assertEqual(link.next_checkouts, 1e18, "nothing read them again")
        w, ran = uplink.Wants(), set()
        w.scan = w.checkouts = True   # its rerun
        with mock.patch.object(uplink.sminos, "known_logs", return_value=[]):
            link.react_passes(w, ran)
        self.assertIn(("checkouts",), ran - link.deferred_now)
        self.assertEqual(link.next_checkouts, 0.0, "read afresh by the scan")


    def test_a_rerun_nothing_clears_backs_off_doubling_once_a_pass(self):
        link, uplink, _ = self.link()
        link.owed, link.deferred_now = {}, set()
        link.defer(("scan",))
        mono = time.monotonic()
        gaps = [link.owed[("scan",)]["at"] - mono]
        for _ in range(3):
            mono = link.owed[("scan",)]["at"]   # it fell due; the pass ran it and neither cleared nor deferred it
            link.deferred_now = set()
            link.paced_reruns([("scan",)], mono)
            gaps.append(link.owed[("scan",)]["at"] - mono)
        self.assertEqual([round(g, 3) for g in gaps], [0.5, 1.0, 2.0, 4.0])
        tries = link.owed[("scan",)]["tries"]
        link.deferred_now = set()
        link.defer(("scan",))   # a pass that deferred it anew: the one step is defer's
        link.paced_reruns([("scan",)], link.owed[("scan",)]["at"] - 1)
        self.assertEqual(link.owed[("scan",)]["tries"], tries + 1)


    def test_a_status_wake_a_hair_early_writes(self):
        link, uplink = self.waiting_link()
        link.status_said, link.status_at = {"old": 1}, time.monotonic() - (uplink.STATUS_EVERY - 0.004)
        link.status_now = lambda: {"new": 1}
        with mock.patch.object(uplink.sminos, "write_json") as wrote:
            link.write_status()
        self.assertEqual(len(wrote.call_args_list), 1, "not one more wake 4 ms later for it")


class BlindStandalone(unittest.TestCase):
    """The review of M9: an uplink on a projection of its own (no provider at its start) whose kernel waiter was
    refused runs on its pass alone; once one can be had, its feed ends (FeedLost), so its supervisor's restart
    puts it on a real waiter. No `daemon run` is in this case's home."""

    def test_a_standalone_feed_blind_at_its_start_ends_once_a_kernel_waiter_can_be_had(self):
        import collections
        import sminos_feed as feed_mod
        import sminos_uplink as uplink
        P = sminos_projection
        hook = os.path.join(os.environ["SMINOS_HOME"], "daemon", P.INJECT_NO_WAITER)
        open(hook, "a").close()
        self.addCleanup(lambda: os.path.exists(hook) and os.unlink(hook))
        with mock.patch.dict(os.environ, SMINOS_WAITER_INJECT="1"), mock.patch.object(P, "BLIND_EVERY", 0.3):
            feed = feed_mod.Feed()
            feed_mod.connect(feed, wait=0)
        self.addCleanup(feed.close)
        p = feed.source.p
        self.assertEqual(feed.mode, "standalone")
        self.assertTrue(p.blind, "its kernel waiter refused at its start")
        link = uplink.Link.__new__(uplink.Link)
        link.generation, link.figures, link.feed = 1, collections.Counter(), feed
        link.take_feed = lambda: None
        time.sleep(1.0)   # passes ran, still refused
        self.assertFalse(p.recovered)
        os.unlink(hook)
        self.assertTrue(wait_for(lambda: p.recovered, 10, 0.05), "a pass found a kernel waiter can be had")
        with self.assertRaises(uplink.FeedLost):
            link.react()
        feed.close()
        again = feed_mod.Feed()   # the supervisor's restart: its feed chosen again
        feed_mod.connect(again, wait=0)
        self.addCleanup(again.close)
        self.assertEqual(again.mode, "standalone")
        self.assertIsNone(again.source.p.blind, "on a real waiter")
        self.assertIsInstance(again.source.p.w, sminos_projection.waiter_mod.Waiter)


class Stop(unittest.TestCase):
    def test_a_stop_that_comes_as_the_main_thread_takes_a_frame_is_no_deadlock(self):
        """The main thread holds the queue's lock for a moment at each frame it takes, and the event's as it waits
        between connections: a handler that took either there would wait for itself, and the uplink never end."""
        for held in ("items.mutex", "halt._cond"):
            with self.subTest(held=held):
                code = """if True:
                    import os, queue, signal, sys, threading, time
                    sys.path.insert(0, %r)
                    import sminos_uplink as uplink
                    items, halt = queue.Queue(), threading.Event()
                    uplink.WAKES.append(lambda: items.put(("wake",)))
                    uplink.stop_on((signal.SIGTERM,), halt)
                    signal.signal(signal.SIGUSR2, lambda *_: None)
                    os.kill(os.getpid(), signal.SIGUSR2)
                    print(halt.wait(0.3), end=" ")   # another signal is no stop
                    with %s:
                        os.kill(os.getpid(), signal.SIGTERM)
                        time.sleep(0.2)
                    print(halt.wait(10), items.get(timeout=10))
                """ % (SCRIPTS, held)
                got = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=30)
                self.assertEqual((got.returncode, got.stdout), (0, "False True ('wake',)\n"), got.stderr)


class Window(Machine):
    """item 9's upload window across a restart of `daemon run`."""

    def test_an_upload_refused_at_the_window_completes_after_a_restart(self):
        real = endpoint_standin.Conn.read_line
        stalled = [False]

        def read_line(conn, timeout=None):
            while stalled[0] and conn.number:
                time.sleep(0.05)
            return real(conn, timeout)
        endpoint_standin.Conn.read_line = read_line
        self.addCleanup(setattr, endpoint_standin.Conn, "read_line", real)
        stalled[0] = True
        size, n = 60000, (4 << 20) // 60000 + 12
        texts = ["window %d %s %s" % (i, uuidlib.uuid4().hex, "x" * size) for i in range(n)]
        for t in texts:
            self.append(self.sid, t)
        self.assertTrue(wait_for(lambda: self.status().get("window", {}).get("deferrals", 0) > 0, 30),
                        "the uplink says its window is full: %s" % self.log())
        self.assertIn("the upload window is full", self.log())
        with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "uplink.lock")) as f:
            up = int(f.read().split()[1])
        self.daemon.send_signal(signal.SIGKILL)
        self.daemon.wait(10)
        self.assertTrue(wait_for(lambda: not sminos.pid_alive(up), 20, 0.05),
                        "its uplink ended with it, its lane stuck on an endpoint not reading")
        stalled[0] = False
        self.start_daemon()
        marks = [t[:len("window 00 ") + 32] for t in texts]
        self.assertTrue(wait_for(lambda: all(self.uploaded(m) for m in marks), 60, 0.2),
                        "every event up after the restart: %d of %d; %s"
                        % (sum(self.uploaded(m) for m in marks), n, self.log()))


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
