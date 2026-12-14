#!/usr/bin/env python3
"""Threads the Agent tool starts, and TaskStop's stop (the sminos agent tools
spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B5 and
B6; acceptance A6 to A8), against the test engine:

- `spawn --thread` is a session's alone, answers one JSON line, and refuses
  before anything is launched what it can tell then;
- a launch confirmed within the call answers the thread's address; the seat
  names its spawner (`by`, the record's origin), and its preamble names the
  address to report to (the subagent's, given --subagent);
- a launch that outlasts the call is an accepted request whose outcome comes
  by message, as the requesting session's own event to its own loop, with no
  reply line; told once;
- a launch cut short after it was accepted, and an outcome lost with its
  worker, each reach the requester as not known, with where to look, and
  neither is launched again;
- a request is owned while its call or worker lives (a worker not yet running
  included), and two sweeps never act on one; an outcome message whose append
  failed stays owed and is told by the next sweep, once;
- a background session asks only while a daemon runs; a thread carries its
  requester's owners and policy;
- the subagent's address is published only where the spawner's session is;
- `halt` stops a background thread's process under its wake lock, keeps its
  seat, and its next message wakes it; it refuses a session its human opened,
  a thread on another machine, scope tokens and agent addresses, and with
  --own a thread this session did not start.

Hermetic: test_wake_delivery.Deliveries (test_wake.Engine: HOME, SMINOS_HOME
and the engine's state temporary, the engine first on PATH).
Run: python3 -B sminos/tests/test_agent_threads.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import fcntl
import io
import json
import os
import subprocess
import sys
import time
import types
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_wake_delivery import Deliveries  # noqa: E402
from test_wake_seat import sminos, wait_for  # noqa: E402
import sminos_agent_threads as at  # noqa: E402
import sminos_control as control  # noqa: E402
import sminos_records as records  # noqa: E402

AGENT = "a50a3cc217bc7d7f2"


class Threads(Deliveries):
    def setUp(self):
        super().setUp()
        self.me, self.inbox = self.requester()

    def requester(self, name="lead"):
        """A live session its human opened, a member, with an inbox: (session, its inbox's file)."""
        sid = str(uuid.uuid4())
        received = self.terminal(sid, name)
        self.reconcile()
        return sid, received

    def thread(self, *args, sender=None, cwd=None):
        """`spawn ... --thread` as `sender`: (exit, the JSON line it answered, everything it wrote)."""
        with mock.patch.dict(os.environ, {}):
            if sender is False:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = sender or self.me
            code, out = self.cli("spawn", *args, "--thread", cwd=cwd)
        lines = [ln for ln in out.splitlines() if ln.startswith("{")]
        return code, json.loads(lines[-1]) if lines else None, out

    def requests(self):
        d = os.path.join(sminos.root(), at.STORE)
        return [at.read(n[:-5]) for n in sorted(os.listdir(d)) if n.endswith(".json")] if os.path.isdir(d) else []

    def frames_of(self, path, word):
        return [x for x in self.received(path) if word in x]

    def fresh_launches(self):
        return [c for c in self.calls() if "--bg" in c["argv"] and "--resume" not in c["argv"]]

    def seat_of(self, alias):
        sminos.forget_caches()
        return next((s for s in sminos.seats() if s["alias"] == alias), None)

    def first_task(self, alias):
        """The task the seat's session was launched with (its record keeps it)."""
        return self.seat_of(alias)["task"]


class Refused(Threads):
    def test_a_call_with_no_session_is_refused_never_the_operators(self):
        code, got, out = self.thread("t1", "work", sender=False)
        self.assertNotEqual(code, 0)
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("never taken as the operator's", got["reason"])
        self.assertEqual(self.fresh_launches(), [])
        self.assertEqual(self.requests(), [])

    def test_what_can_be_told_before_a_launch_is_refused_with_its_reason(self):
        for args, words in ((["t1", "work", "--host", "elsewhere"], "not enrolled in an org"),
                            (["t1", "work", "--host", "elsewhere", "--isolation", "remote"], "different places"),
                            (["log", "work"], "reserved"),
                            (["t 1", "work"], "bad alias"),
                            (["t1", "work", "--subagent", "a/b"], "--subagent")):
            with self.subTest(args=args):
                code, got, out = self.thread(*args)
                self.assertEqual(got["outcome"], "refused", out)
                self.assertIn(words, got["reason"])
        self.assertEqual(self.fresh_launches(), [])

    def test_a_background_session_with_no_daemon_is_refused_and_asks_once_one_runs(self):
        sid = str(uuid.uuid4())
        self.session(sid=sid, kind="bg", name="bgsess")
        self.reconcile()
        code, got, out = self.thread("t1", "work", sender=sid)
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("no sminos daemon runs", got["reason"])
        self.assertEqual(self.fresh_launches(), [])
        path = sminos.daemon_module().run_lock_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            code, got, out = self.thread("t1", "work", sender=sid)
        self.assertEqual(got["outcome"], "started", out)

    def test_a_session_that_is_no_member_is_refused(self):
        code, got, out = self.thread("t1", "work", sender=str(uuid.uuid4()))
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("no member", got["reason"])

    def test_this_machines_own_name_is_here(self):
        code, got, out = self.thread("t1", "work", "--host", sminos.host_name())
        self.assertEqual(got["outcome"], "started", out)

    def test_this_machines_own_name_in_another_case_is_here(self):
        code, got, out = self.thread("t1", "work", "--host", sminos.host_name().upper())
        self.assertEqual(got["outcome"], "started", out)

    def route(self, host, isolation=""):
        """route_now's answer: ("route", where) or ("refused", its reason)."""
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                return "route", at.route_now(host, isolation)
        except SystemExit:
            return "refused", json.loads(out.getvalue().strip().splitlines()[-1])["reason"]

    def test_remote_is_refused_where_devcloud_is_not_installed(self):
        with mock.patch.object(sminos.threads_module(), "find_devcloud", return_value=(None, "nowhere")):
            self.assertEqual(self.route("", "remote"),
                             ("refused", 'isolation "remote" opens a thread on a new devcloud VM, and devcloud is not '
                                         'installed here'))
        self.assertEqual(self.route("", "remote"), ("route", at.NEW))

    def test_an_alias_a_live_seat_holds_is_the_calls_refusal(self):
        self.assertEqual(self.thread("t1", "work")[1]["outcome"], "started")
        code, got, out = self.thread("t1", "again")
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("filled", got["reason"])
        self.assertEqual(len(self.fresh_launches()), 1)


class OnAVM(Threads):
    """launch_on's outcome, read from the VM driver's track (sminos_on.spawn_on, mocked: test-on.sh runs it whole)."""

    REC = {"alias": "t3", "task": "x", "worktree": "", "brief": "", "model": "", "effort": None, "on": "vm1",
           "project": "p-1", "session": "a1b2c3d4-0000-4000-8000-00000000c0de", "agent": "", "report_to": "@p-1/a1b2c3d4"}

    def launched(self, run):
        on = sminos.sibling_module("sminos_on")
        with mock.patch.object(on, "spawn_on", side_effect=run), contextlib.redirect_stderr(io.StringIO()):
            return at.launch_on(dict(self.REC))

    def test_a_whole_success_is_started_on_that_machine_with_the_vm_it_made(self):
        def run(a, track, thread):
            self.assertEqual((a.on, a.cwd, thread["report_to"]), ("vm1", "", "@p-1/a1b2c3d4"))
            track.update(made="vm1", spawned={"alias": "t3", "session": "eeee2222-0000-4000-8000-0000000000aa",
                                              "project": {"id": "p-1", "name": "repo"}, "cwd": "/w", "machine": "vm1"})
            sys.exit(0)
        got = self.launched(run)
        # Pinned to the session: the alias may be a seat of another machine too (spawn_here holds it unique on one).
        self.assertEqual((got["outcome"], got["address"], got["machine"], got["short"]),
                         ("started", "@p-1/eeee2222", "vm1", "eeee2222"))
        self.assertIn("reachable once vm1's events arrive here", got["note"])
        self.assertIn("devcloud vm down vm1 ends it", got["note"])

    def test_each_try_reports_to_the_project_the_requester_is_in_then(self):
        on = sminos.sibling_module("sminos_on")
        seen = []

        def run(a, track, thread):
            c = types.SimpleNamespace(thread=thread)
            seen.append(on.thread_now(c, {"project": "p-1"}))
            seen.append(on.thread_now(c, {"project": "p-2"}))   # moved while the launch waited
            sys.exit(1)
        self.launched(run)
        self.assertEqual(seen, [{"report_to": "@p-1/a1b2c3d4", "by_agent": ""},
                                {"report_to": "@p-2/a1b2c3d4", "by_agent": ""}])
        rec = dict(self.REC, agent=AGENT)
        with mock.patch.object(on, "spawn_on", side_effect=run), contextlib.redirect_stderr(io.StringIO()):
            seen.clear()
            at.launch_on(rec)
        address = sminos.agent_address("p-2", rec["session"], AGENT)
        self.assertEqual(seen[1], {"report_to": address, "by_agent": address})

    def test_a_project_the_vms_enrollment_does_not_carry_gets_no_address(self):
        def run(a, track, thread):
            track["spawned"] = {"alias": "t3", "session": "eeee2222-0000-4000-8000-0000000000aa", "cwd": "/w",
                                "project": {"id": "p-2", "name": "other"}, "machine": "vm1",
                                "not_carried": sminos.NOT_CARRIED_WORDS[0]}
            sys.exit(0)
        got = self.launched(run)
        self.assertEqual((got["outcome"], got["address"]), ("started", ""))
        self.assertIn("nothing said from here reaches it", got["unreachable"])
        self.assertNotIn("SendMessage", at.outcome_text({"id": "0" * 16, "alias": "t3", "outcome": got}))

    def test_a_started_message_for_a_vm_thread_gives_its_stop_and_its_end_there(self):
        o = {"outcome": "started", "alias": "t3", "address": "@p-1/eeee2222", "short": "eeee2222", "machine": "vm1",
             "session": "eeee2222-0000-4000-8000-0000000000aa"}
        text = at.outcome_text({"id": "0" * 16, "alias": "t3", "outcome": o})
        self.assertIn("devcloud vm ssh vm1 -- sminos halt @eeee2222-0000-4000-8000-0000000000aa", text)
        self.assertIn("devcloud vm ssh vm1 -- sminos retire eeee2222-0000-4000-8000-0000000000aa", text)
        self.assertNotIn("sminos halt", at.outcome_text({"id": "0" * 16, "alias": "t1", "outcome": {**o, "machine": ""}}))

    def test_a_host_named_new_is_never_the_drivers_new(self):
        with mock.patch.object(sminos, "enrollment", return_value={"org": "o", "machine": "mac", "url": ""}):
            got = Refused.route(self, "new")
        self.assertEqual(got[0], "refused")
        self.assertIn("reads it as a new VM to make", got[1])

    def test_the_vms_own_refusal_is_the_reason(self):
        def run(a, track, thread):
            track["said"] = "vm1's sminos refused it: seat repo/t3 is filled (working)"
            sys.exit(4)
        self.assertEqual(self.launched(run)["reason"], "vm1's sminos refused it: seat repo/t3 is filled (working)")

    def test_what_the_driver_says_is_not_known_is_unknown_with_where_to_look_there(self):
        def run(a, track, thread):
            track.update(reaching="vm1", unknown=True, said="spawn --on: the outcome on vm1 is not known (x)")
            sys.exit(1)
        got = self.launched(run)
        self.assertEqual((got["outcome"], got["reason"]), ("unknown", "spawn --on: the outcome on vm1 is not known (x)"))
        self.assertIn("devcloud vm ssh vm1 -- sminos list shows whether t3 runs there", got["where"])

    def test_anything_else_is_a_refusal_in_the_drivers_last_words(self):
        def run(a, track, thread):
            sys.stderr.write("sminos: making a VM\nsminos: spawn --on: this machine is not enrolled\n")
            sys.exit(1)
        self.assertEqual(self.launched(run), {"outcome": "refused", "reason": "spawn --on: this machine is not enrolled"})

    def test_a_failure_once_the_vm_was_reached_is_unknown_never_a_refusal(self):
        def run(a, track, thread):
            track["reaching"] = "vm1"
            raise RuntimeError("boom")
        got = self.launched(run)
        self.assertEqual(got["outcome"], "unknown")
        self.assertIn("boom", got["reason"])


class Started(Threads):
    def test_a_launch_confirmed_within_the_call_answers_the_threads_address(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)
        code, got, out = self.thread("t1", "the task", "--brief", "keeps the docs", "--isolation", "worktree")
        self.assertEqual(code, 0, out)
        self.assertEqual((got["outcome"], got["alias"], got["address"]), ("started", "t1", "@t1"), out)
        s = self.seat_of("t1")
        self.assertEqual(s["current"], got["session"])
        self.assertEqual(s["brief"], "keeps the docs")
        # The worktree made by sminos and the seat launched in it, never the engine's --worktree (#89).
        launch = self.fresh_launches()[0]
        self.assertNotIn("--worktree", launch["argv"])
        here = os.path.join(os.path.realpath(self.root), ".claude", "worktrees", "t1")
        self.assertEqual(os.path.realpath(launch["cwd"]), here)
        self.assertEqual(got["worktree"], "t1")
        self.assertNotIn("note", got)
        # Its spawner is this session: the joined's `by` and the record's origin.
        joined = [e for e in self.log() if e["kind"] == "joined" and e.get("session") == got["session"]]
        self.assertEqual(joined[-1]["by"], "lead")
        self.assertEqual(records.read(got["session"])["origin"]["spawnerSession"], self.me)
        # Its preamble names the address to report to: this session's, as a reply line names it.
        task = self.first_task("t1")
        self.assertIn('SendMessage to "@%s/%s"' % (self.p.id, self.me[:8]), task)
        self.assertIn("the task", task)
        # Answered in the call: nothing told by message.
        rec = self.requests()[0]
        self.assertEqual(rec["answer"], "call")
        self.assertNotIn("task", rec)
        time.sleep(0.5)
        self.assertEqual(self.frames_of(self.inbox, "thread request"), [])

    def test_an_alias_another_machine_holds_too_is_answered_by_the_address_that_reaches_this_one(self):
        # spawn_here keeps an alias free in this machine's group alone; a tag also sees the project's other machines.
        other = "bbbb3333-0000-4000-8000-0000000000bb"
        sminos.log_append(self.p, "beta/" + other, "joined", session=other, alias="t7", name_source="user",
                          machine="beta", cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive")
        sminos.forget_caches()
        code, got, out = self.thread("t7", "work")
        self.assertEqual(got["outcome"], "started", out)
        self.assertEqual(got["address"], "@%s/%s" % (self.p.id, got["short"]), "never the ambiguous @t7")
        self.assertTrue(sminos.addresses_session(got["address"], got["session"]))
        code, out = self.cli("halt", got["address"])
        self.assertEqual(code, 0, out)
        self.assertIn("stopped t7", out)

    def test_under_a_worktree_create_hook_the_engine_makes_it_and_the_wake_limit_is_said(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)
        os.makedirs(os.path.join(self.root, ".claude"), exist_ok=True)
        with open(os.path.join(self.root, ".claude", "settings.json"), "w") as f:
            json.dump({"hooks": {"WorktreeCreate": [{"hooks": [{"type": "command", "command": "true"}]}]}}, f)
        code, got, out = self.thread("t3", "work", "--isolation", "worktree")
        self.assertEqual(got["outcome"], "started", out)
        launch = self.fresh_launches()[0]
        self.assertEqual(launch["argv"][launch["argv"].index("--worktree") + 1], "t3")
        self.assertEqual(os.path.realpath(launch["cwd"]), os.path.realpath(self.root))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude", "worktrees", "t3")), "nothing made here")
        self.assertIn("#89", got["note"])
        self.assertIn("Note: a WorktreeCreate hook is configured",
                      at.outcome_text({"id": "r", "alias": "t3", "outcome": got}))

    def test_a_subagents_thread_reports_to_the_subagent(self):
        code, got, out = self.thread("t2", "work", "--subagent", AGENT)
        self.assertEqual(got["outcome"], "started", out)
        address = sminos.agent_address(self.p.id, self.me, AGENT)
        self.assertIn('SendMessage to "%s"' % address, self.first_task("t2"))
        self.assertIn("a subagent of lead", self.first_task("t2"))
        self.assertEqual(self.seat_of("t2")["spawner_agent"], address)

    def test_the_thread_carries_its_requesters_owners_and_policy(self):
        member = "0123456789abcdef0123456789abcdef"
        records.add_owner(self.me, member, {"act": "test"})
        records.set_policy(self.me, lambda access, shares: ("private", [{"member": member, "grade": "view"}]))
        mine = records.read(self.me)
        got = self.thread("t13", "work")[1]
        self.assertEqual(got["outcome"], "started")
        rec = records.read(got["session"])
        self.assertIn(member, rec["owners"])
        self.assertEqual(rec["owners"], mine["owners"])
        self.assertEqual((rec["access"], rec["shares"]), ("private", [{"member": member, "grade": "view"}]))
        self.assertEqual(rec["origin"]["spawnerSession"], self.me)

    def test_a_name_left_out_is_derived_from_the_description_and_kept_free(self):
        got = self.thread("", "work", "--brief", "Review the PR!")[1]
        self.assertEqual(got["alias"], "review-the-pr")
        again = self.thread("", "work", "--brief", "Review the PR!")[1]
        self.assertEqual(again["alias"], "review-the-pr-2")


class Pending(Threads):
    def test_a_launch_that_outlasts_the_call_is_accepted_and_its_address_follows_by_message(self):
        self.switch("bg-sleep", 2)
        code, got, out = self.thread("t3", "work", "--within", "0.2")
        self.assertEqual(code, 0, out)
        self.assertEqual((got["outcome"], got["alias"]), ("accepted", "t3"), out)
        self.assertRegex(got["request"], r"^[0-9a-f]{16}$")
        frame = wait_for(lambda: self.frames_of(self.inbox, got["request"]), timeout=30)
        self.assertTrue(frame, "the outcome reached the requester")
        self.assertIn("runs: @t3", frame[0])
        self.assertNotIn("To reply", frame[0])
        told = [e for e in self.log() if e.get(at.SPAWN_MARK) == got["request"]]
        self.assertEqual(len(told), 1)
        self.assertEqual((told[0]["kind"], sminos.writer_session(told[0]["writer"])), ("say", self.me))
        self.assertEqual(told[0]["to"], [{"session": self.me, "alias": "lead"}])
        rec = wait_for(lambda: (lambda r: r if r.get("told") else None)(at.read(got["request"])))
        self.assertEqual(rec["answer"], "message")
        # Told once: a sweep after finds it told, and the log keeps one.
        at.duty()
        time.sleep(0.3)
        self.assertEqual(len(self.frames_of(self.inbox, got["request"])), 1)
        self.assertEqual(len(self.fresh_launches()), 1)

    def test_a_refusal_that_comes_after_the_call_is_told_by_message(self):
        self.assertEqual(self.thread("t4", "work")[1]["outcome"], "started")
        self.switch("bg-sleep", 1)
        code, got, out = self.thread("t4", "again", "--within", "0")
        if got["outcome"] == "accepted":
            frame = wait_for(lambda: self.frames_of(self.inbox, got["request"]), timeout=30)
            self.assertIn('"t4" you asked for with the Agent tool was not started', frame[0])
        else:   # the worker refused before the call looked once
            self.assertEqual(got["outcome"], "refused", out)


class NotKnown(Threads):
    def accepted_by_hand(self, alias="t5", agent=""):
        """A request accepted whose worker died before it settled anything (its locks free)."""
        rid = os.urandom(8).hex()
        at.write({"id": rid, "created": time.time(), "alias": alias, "task": "work", "brief": None, "model": None,
                  "effort": None, "worktree": "", "cwd": self.root, "session": self.me, "agent": agent,
                  "project": self.p.id, "report_to": at.loop_address(self.p, self.me, agent), "answer": "message"})
        return rid

    def test_a_launch_cut_short_after_it_was_accepted_reaches_the_requester_as_not_known_and_is_not_relaunched(self):
        rid = self.accepted_by_hand()
        at.duty()
        rec = at.read(rid)
        self.assertEqual(rec["outcome"]["outcome"], "unknown")
        self.assertIn("sminos list", rec["outcome"]["where"])
        frame = wait_for(lambda: self.frames_of(self.inbox, rid), timeout=20)
        self.assertIn("is not known", frame[0])
        self.assertIn("Before trying again, look", frame[0])
        self.assertEqual(self.fresh_launches(), [], "nothing launched it again")
        at.duty()
        self.assertEqual(len([e for e in self.log() if e.get(at.SPAWN_MARK) == rid]), 1, "told once")

    def test_an_outcome_lost_with_its_worker_is_not_known_in_the_call_and_nothing_launches(self):
        with mock.patch.object(at, "start_worker", lambda rid, cwd, lock: subprocess.Popen(["true"]).pid):
            code, got, out = self.thread("t6", "work", "--within", "5")
        self.assertEqual(got["outcome"], "unknown", out)
        self.assertIn("sminos list", got["where"])
        self.assertEqual(self.fresh_launches(), [])

    def test_a_teller_cut_short_after_its_append_tells_nothing_twice(self):
        rid = self.accepted_by_hand()
        at.settle(rid, at.unknown_outcome(at.read(rid), "cut short"))
        first = at.tell(at.read(rid))
        self.assertTrue(first.get("event"))
        again = at.tell(at.read(rid))   # the record's note never written: the log's mark finds it
        self.assertEqual(again, first)
        self.assertEqual(len([e for e in self.log() if e.get(at.SPAWN_MARK) == rid]), 1)

    def test_an_append_that_failed_stays_owed_and_the_next_sweep_tells_it_once(self):
        rid = self.accepted_by_hand()
        real = sminos.say_appends

        def failing(*args, **kw):
            raise OSError("disk full")
        with mock.patch.object(sminos, "say_appends", failing):
            at.duty()
        rec = at.read(rid)
        self.assertEqual(rec["outcome"]["outcome"], "unknown")
        self.assertIsNone(rec.get("told"), "not told: owed still")
        self.assertIn("disk full", rec["tell_error"])
        self.assertEqual(self.frames_of(self.inbox, rid), [])
        self.assertIs(sminos.say_appends, real)
        at.duty()
        rec = at.read(rid)
        self.assertTrue(rec["told"].get("event"), rec)
        self.assertNotIn("tell_error", rec)
        self.assertTrue(wait_for(lambda: self.frames_of(self.inbox, rid), timeout=20))
        at.duty()
        self.assertEqual(len([e for e in self.log() if e.get(at.SPAWN_MARK) == rid]), 1, "told once")

    def moved(self):
        """The requester joins another project of this machine: that project."""
        root = os.path.join(self.home, "elsewhere")
        subprocess.run(["git", "init", "-q", root], check=True)
        sminos.forget_caches()
        other = sminos.resolve_project(root)
        sminos.project_path(other, "log")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.me}):
            code, out = self.cli("join", other.name)
        self.assertEqual(code, 0, out)
        sminos.forget_caches()
        return other

    def test_an_outcome_owed_to_a_requester_that_moved_reaches_it_where_it_is_now_once(self):
        rid = self.accepted_by_hand()
        other = self.moved()
        at.duty()
        rec = at.read(rid)
        self.assertTrue(rec["told"].get("event"), rec)
        self.assertTrue(wait_for(lambda: self.frames_of(self.inbox, rid), timeout=20), "it reached the requester")
        told = [e for e in sminos.log_read(other) if e.get(at.SPAWN_MARK) == rid]
        self.assertEqual(len(told), 1, "in the project it is a member of now")
        # Its mark is found across the move: told in the first project before it, never told again.
        rid2 = self.accepted_by_hand("t15")
        at.settle(rid2, at.unknown_outcome(at.read(rid2), "cut short"))
        sminos.say_appends(self.p, self.me, "say", [{"session": self.me, "alias": "lead"}], "told before the move",
                           None, "lead", extra={at.SPAWN_MARK: rid2})
        self.assertEqual(at.tell(at.read(rid2)).get("event") is not None, True)
        self.assertEqual([e for e in sminos.log_read(other) if e.get(at.SPAWN_MARK) == rid2], [])

    def test_an_outcome_whose_request_names_a_project_gone_since_reaches_the_conversation_where_it_is(self):
        rid = self.accepted_by_hand()
        at.settle(rid, at.unknown_outcome(at.read(rid), "cut short"))
        at.update(rid, lambda r: r.update(project="no-such-project"))
        got = at.tell(at.read(rid))
        self.assertTrue(got.get("event"), got)
        self.assertEqual(len([e for e in self.log() if e.get(at.SPAWN_MARK) == rid]), 1)
        self.assertEqual(at.tell(at.read(rid)), got, "its mark found: told once")
        # Both gone: the project, and any membership of its conversation here.
        rid2 = self.accepted_by_hand("t20")
        at.settle(rid2, at.unknown_outcome(at.read(rid2), "cut short"))
        at.update(rid2, lambda r: r.update(project="no-such-project", session=str(uuid.uuid4())))
        self.assertIn("refused", at.tell(at.read(rid2)))

    def test_an_outcome_that_can_never_be_told_expires(self):
        rid = self.accepted_by_hand()
        at.settle(rid, at.unknown_outcome(at.read(rid), "cut short"))
        # No conversation to tell: its project gone, and its session a member of none here (none continues it).
        at.update(rid, lambda r: r.update(project="no-such-project", session=str(uuid.uuid4())))
        at.duty()
        self.assertIn("refused", at.read(rid)["told"])
        at.update(rid, lambda r: r.update(settled=time.time() - at.KEPT - 1))
        at.duty()
        self.assertIsNone(at.read(rid), "removed past KEPT")
        self.assertFalse([n for n in os.listdir(os.path.join(sminos.root(), at.STORE)) if n.startswith(rid)])

    def test_a_tick_leaves_a_settled_answered_record_untouched(self):
        for answered in ("call", "told"):
            with self.subTest(answered=answered):
                rid = self.accepted_by_hand()
                at.settle(rid, at.unknown_outcome(at.read(rid), "cut short"))
                if answered == "call":
                    at.update(rid, lambda r: r.update(answer="call"))
                else:
                    at.duty()
                    self.assertTrue(at.read(rid).get("told"))
                path = at.path_of(rid)
                os.utime(path, (1_000_000_000, 1_000_000_000))
                with open(path, "rb") as f:
                    before = f.read()
                at.duty()
                self.assertEqual(os.stat(path).st_mtime, 1_000_000_000, "not rewritten")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), before)

    def test_a_subagents_outcome_goes_into_that_subagent_labelled_with_no_reply_line(self):
        told = []

        def post(path, body, wait_ms=control.COMMAND_WAIT_MS):
            told.append(body)
            return 200, {"ok": True, "result": {"sent": True}}
        rid = self.accepted_by_hand(agent=AGENT)
        at.settle(rid, at.unknown_outcome(at.read(rid), "cut short"))
        with mock.patch.object(control, "post_command", post):
            at.tell(at.read(rid))
        self.assertEqual([b["op"] for b in told], ["peer-tell"])
        self.assertEqual(told[0]["agentId"], AGENT)
        self.assertIn(rid, told[0]["text"])
        self.assertNotIn("To reply", told[0]["text"])
        self.assertNotIn("this message is for your subagent", told[0]["text"], "the label comes off")
        e = [e for e in self.log() if e.get(at.SPAWN_MARK) == rid][0]
        self.assertEqual(e["to"], [{"session": self.me, "alias": "lead", "agent": AGENT}])
        self.assertTrue(e["text"].startswith(sminos.agent_label(AGENT)), "labelled by construction")
        self.assertEqual(self.frames_of(self.inbox, rid), [], "not the main loop")


class Owned(Threads):
    """Who owns a request, by its locks: deterministic, by holding them here or in a gated process."""

    def accepted(self, alias="t14"):
        rid = os.urandom(8).hex()
        at.write({"id": rid, "created": time.time(), "alias": alias, "task": "work", "brief": None, "model": None,
                  "effort": None, "worktree": "", "cwd": self.root, "session": self.me, "agent": "",
                  "project": self.p.id, "report_to": at.loop_address(self.p, self.me, ""), "answer": "message"})
        return rid

    def test_a_request_another_sweep_holds_is_left_alone(self):
        rid = self.accepted()
        other = at.hold(rid, "lock")   # another sweep, between its two takes
        try:
            at.duty()
            self.assertIsNone(at.read(rid).get("outcome"), "not settled under another owner")
        finally:
            os.close(other)
        other = at.hold(rid, "wait")   # a sweep that took .wait first (or the call, still deciding)
        try:
            at.duty()
            self.assertIsNone(at.read(rid).get("outcome"))
        finally:
            os.close(other)
        at.duty()
        self.assertEqual(at.read(rid)["outcome"]["outcome"], "unknown")
        self.assertEqual(len([e for e in self.log() if e.get(at.SPAWN_MARK) == rid]), 1)

    def test_a_worker_not_yet_running_owns_its_request_from_its_spawn(self):
        rid = self.accepted()
        gate = os.path.join(self.root, "gate")
        open(gate, "w").close()
        lock = at.hold(rid, "lock")
        argv = [sys.executable, "-c", "import os, time\nwhile os.path.exists(%r): time.sleep(0.02)" % gate]
        pid = at.spawn_owner(rid, self.root, lock, argv)
        os.close(lock)   # as the call does: the gated process alone holds it now
        try:
            at.duty()
            self.assertIsNone(at.read(rid).get("outcome"), "a worker that has run no line yet still owns it")
        finally:
            os.unlink(gate)
            os.waitpid(pid, 0)
        at.duty()
        self.assertEqual(at.read(rid)["outcome"]["outcome"], "unknown", "swept once its process is gone")

    def test_the_record_is_never_there_unowned_at_its_start(self):
        seen = []
        real = at.write

        def looking(rec):
            real(rec)
            seen.append((at.held(rec["id"], "wait"), at.held(rec["id"], "lock")))
        with mock.patch.object(at, "write", looking):
            got = self.thread("t15", "work")[1]
        self.assertEqual(got["outcome"], "started")
        self.assertEqual(seen[0], (True, True), "both locks held when the record first appears")


class Published(Threads):
    def row(self, sid, private):
        sminos.forget_caches()
        return next(sminos.member_json(m, self.p, private=private) for m in sminos.project_rows(self.p)
                    if m.session == sid)

    def test_the_subagents_address_goes_only_where_the_spawners_session_goes(self):
        got = self.thread("t7", "work", "--subagent", AGENT)[1]
        address = sminos.agent_address(self.p.id, self.me, AGENT)
        mine = self.row(got["session"], private=True)
        self.assertEqual(mine["by_agent"], address)
        self.assertNotIn("spawner_agent", mine["seat"])
        org = self.row(got["session"], private=False)
        self.assertNotIn("spawner_agent", org["seat"] or {})
        if isinstance((org["origin"] or {}).get("spawnerSession"), str):
            self.assertEqual(org["by_agent"], address)
        else:
            self.assertNotIn("by_agent", org)
        # Withheld with it: an origin the org's view does not name publishes no subagent.
        with mock.patch.object(sminos, "published_spawn", lambda sid, rec: {"origin": {**rec["origin"],
                                                                                      "spawnerSession": None}}):
            self.assertNotIn("by_agent", self.row(got["session"], private=False))
        joined = [e for e in self.log() if e["kind"] == "joined" and e.get("session") == got["session"]]
        self.assertNotIn(address, json.dumps(joined), "no joined publishes it")

    def test_a_refill_without_a_subagent_drops_the_earlier_ones(self):
        got = self.thread("t8", "work", "--subagent", AGENT)[1]
        self.stop(got["session"])
        self.assertEqual(self.thread("t8", "again")[1]["outcome"], "started")
        self.assertNotIn("spawner_agent", self.seat_of("t8"))


class Halt(Threads):
    def halt(self, target, own=False, sender=None):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sender or self.me}):
            return self.cli("halt", target, *(["--own"] if own else []))

    def started(self, alias):
        got = self.thread(alias, "work")[1]
        self.assertEqual(got["outcome"], "started")
        self.assertTrue(wait_for(lambda: self.record(got["session"]) is not None))
        return got["session"]

    def test_a_thread_is_stopped_its_seat_kept_and_its_next_message_wakes_it(self):
        sid = self.started("t9")
        code, out = self.halt("@t9", own=True)
        self.assertEqual(code, 0, out)
        self.assertIn("stopped t9", out)
        self.assertIn("its seat stays", out)
        self.assertIsNone(self.record(sid))
        # This one process listed the transcripts before the engine wrote the thread's (test_wake_seat's `seat`).
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        s = self.seat_of("t9")
        self.assertEqual((s["current"], sminos.state(s)), (sid, "stopped"))
        code, out = self.halt("@t9", own=True)
        self.assertIn("stopped already", out)
        # The next message wakes it.
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.me}):
            code, out = self.cli("say", "--to", "@t9", "wake up")
        self.assertEqual(code, 0, out)
        self.assertTrue(wait_for(lambda: self.record(sid) is not None), "woken")

    def test_a_stop_is_never_confirmed_from_a_job_list_that_cannot_be_read_or_past_a_live_idle_job(self):
        sid = self.started("t17")
        self.assertEqual(self.halt("@t17", own=True)[0], 0)
        self.assertIsNone(self.record(sid))
        with mock.patch.object(sminos, "agents_refresh", lambda: None):
            code, out = self.halt("@t17", own=True)
        self.assertNotEqual(code, 0, out)
        self.assertIn("is not known", out)
        self.assertNotIn("stopped already", out)
        # A live job of the session, idle between turns (normalize_state reads it `done`), is a process that runs.
        idle = {"id": "1d1e0001", "sessionId": sid, "pid": os.getpid(), "state": "idle", "kind": "bg",
                "cwd": self.root}
        stops = []
        with mock.patch.object(sminos, "agents_refresh", lambda: [idle]), \
                mock.patch.object(sminos, "stop_background_turn", lambda *a: stops.append(a)):
            code, out = self.halt("@t17", own=True)
        self.assertEqual(len(stops), 1, out)
        self.assertNotIn("stopped already", out)
        self.assertNotEqual(code, 0, "its process still runs: not confirmed\n" + out)

    def test_a_worktree_thread_stopped_wakes_in_its_worktree(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)
        # A worktree's launch is the slowest: the call waits for it longer than the default 5 s, so a loaded machine
        # answers `started` here too (what the test holds is the wake, not the window).
        got = self.thread("t16", "work", "--isolation", "worktree", "--within", "60")[1]
        self.assertEqual(got["outcome"], "started", got)
        sid = got["session"]
        self.assertTrue(wait_for(lambda: self.record(sid) is not None))
        self.assertEqual(self.halt("@t16", own=True)[0], 0)
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.me}):
            code, out = self.cli("say", "--to", "@t16", "wake up")
        self.assertEqual(code, 0, out)
        self.assertTrue(wait_for(lambda: self.record(sid) is not None), "woken")
        here = os.path.join(os.path.realpath(self.root), ".claude", "worktrees", "t16")
        resumes = [c for c in self.calls() if c["argv"][:3] == ["--bg", "--resume", sid]]
        self.assertEqual([os.path.realpath(c["cwd"]) for c in resumes], [here])
        self.assertTrue(os.path.isdir(here))

    def test_retire_keeps_a_clean_worktree_while_any_ownership_evidence_cannot_be_read(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)
        for alias, broken in (("t18", "seat"), ("t19", "registry")):
            with self.subTest(broken=broken):
                got = self.thread(alias, "work", "--isolation", "worktree", "--within", "60")[1]
                self.assertEqual(got["outcome"], "started", got)
                self.assertTrue(wait_for(lambda: self.record(got["session"]) is not None))
                here = os.path.join(os.path.realpath(self.root), ".claude", "worktrees", alias)
                if broken == "seat":
                    path = os.path.join(sminos.root(), "zz-broken.json")
                    with open(path, "w") as f:
                        f.write("{")   # a seat record there that cannot be read: it may be one working in it
                    try:
                        code, out = self.cli("retire", alias)
                    finally:
                        os.unlink(path)
                    self.assertIn("1 seat record could not be read", out)
                else:
                    def unreadable(*a, **k):
                        raise OSError("the engine session record x.json could not be read")
                    with mock.patch.object(sminos, "running_elsewhere", unreadable):
                        code, out = self.cli("retire", alias)
                    self.assertIn("the engine's session records could not all be read", out)
                self.assertEqual(code, 0, out)
                self.assertIn("left in place", out)
                self.assertTrue(os.path.isdir(here), out)

    def test_a_resume_reads_the_settings_its_launch_saved_not_a_source_gone_since(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)
        source = os.path.join(self.home, "tmp-settings.json")
        with open(source, "w") as f:
            json.dump({"worktree": {"baseRef": "head"}}, f)
        code, out = self.cli("spawn", "t21", "work", "--worktree", "t21", "--settings", source)
        self.assertEqual(code, 0, out)
        sid = self.seat_of("t21")["current"]
        self.assertTrue(wait_for(lambda: self.record(sid) is not None))
        self.assertEqual(self.halt("@t21")[0], 0)
        saved = sminos.launched_settings(self.seat_of("t21"))
        self.assertTrue(saved.startswith(os.path.join(sminos.root(), "settings")), saved)   # the merged file
        os.unlink(source)   # the temporary file the spawn was given: a fresh launch would refuse it, a resume not
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        code, out = self.cli("fill", "t21", "--resume", "go on")
        self.assertEqual(code, 0, out)
        self.assertTrue(wait_for(lambda: self.record(sid) is not None), "woken")
        self.assertEqual(self.halt("@t21")[0], 0)
        code, out = self.cli("fill", "t21", "fresh work")
        self.assertNotEqual(code, 0, out)
        self.assertIn("--settings %s" % source, out, "a fresh fill keeps the strict reading of its source")

    def test_own_stops_only_a_thread_this_session_started(self):
        self.started("t10")
        other, _ = self.requester("other")
        code, out = self.halt("@t10", own=True, sender=other)
        self.assertNotEqual(code, 0)
        self.assertIn("sminos halt @t10", out)
        code, out = self.halt("@t10", sender=other)   # the CLI's own form, which the classifier judges
        self.assertEqual(code, 0, out)

    def test_what_is_not_one_thread_of_this_machine_is_refused_with_why(self):
        self.started("t11")
        for target, words in (("@org", "stops one thread"), ("@log", "stops one thread"),
                              ("@%s.%s" % (self.me, AGENT), "subagent"), ("@lead", "its human opened"),
                              ("t11", "no sminos address")):
            with self.subTest(target=target):
                code, out = self.halt(target)
                self.assertNotEqual(code, 0, out)
                self.assertIn(words, out)

    def test_a_thread_on_another_machine_is_refused(self):
        sid = self.started("t12")
        real = sminos.resolve_to_tag

        def elsewhere(home, tok):
            where, entry, (p, m) = real(home, tok)
            return where, entry, (p, m._replace(local=False, machine="mini"))
        with mock.patch.object(sminos, "resolve_to_tag", elsewhere):
            code, out = self.halt("@t12")
        self.assertNotEqual(code, 0)
        self.assertIn("runs on mini", out)
        self.assertIsNotNone(self.record(sid))


if __name__ == "__main__":
    unittest.main()
