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
import json
import os
import subprocess
import sys
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_wake_delivery import Deliveries  # noqa: E402
from test_wake_seat import sminos, threads, wait_for  # noqa: E402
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
        for args, words in ((["t1", "work", "--host", "elsewhere"], "not built in this version"),
                            (["t1", "work", "--host", "elsewhere", "--isolation", "remote"], "different places"),
                            (["t1", "work", "--isolation", "remote"], "new devcloud VM"),
                            (["log", "work"], "reserved"),
                            (["t 1", "work"], "bad alias"),
                            (["t1", "work", "--subagent", "a/b"], "--subagent")):
            with self.subTest(args=args):
                code, got, out = self.thread(*args)
                self.assertEqual(got["outcome"], "refused", out)
                self.assertIn(words, got["reason"])
        self.assertEqual(self.fresh_launches(), [])

    def test_a_session_that_is_no_member_is_refused(self):
        code, got, out = self.thread("t1", "work", sender=str(uuid.uuid4()))
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("no member", got["reason"])

    def test_this_machines_own_name_is_here(self):
        code, got, out = self.thread("t1", "work", "--host", sminos.host_name())
        self.assertEqual(got["outcome"], "started", out)

    def test_an_alias_a_live_seat_holds_is_the_calls_refusal(self):
        self.assertEqual(self.thread("t1", "work")[1]["outcome"], "started")
        code, got, out = self.thread("t1", "again")
        self.assertEqual(got["outcome"], "refused", out)
        self.assertIn("filled", got["reason"])
        self.assertEqual(len(self.fresh_launches()), 1)


class Started(Threads):
    def test_a_launch_confirmed_within_the_call_answers_the_threads_address(self):
        code, got, out = self.thread("t1", "the task", "--brief", "keeps the docs", "--isolation", "worktree")
        self.assertEqual(code, 0, out)
        self.assertEqual((got["outcome"], got["alias"], got["address"]), ("started", "t1", "@t1"), out)
        s = self.seat_of("t1")
        self.assertEqual(s["current"], got["session"])
        self.assertEqual(s["brief"], "keeps the docs")
        launch = self.fresh_launches()[0]["argv"]
        self.assertEqual(launch[launch.index("--worktree") + 1], "t1")
        self.assertEqual(got["worktree"], "t1")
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

    def test_a_subagents_thread_reports_to_the_subagent(self):
        code, got, out = self.thread("t2", "work", "--subagent", AGENT)
        self.assertEqual(got["outcome"], "started", out)
        address = sminos.agent_address(self.p.id, self.me, AGENT)
        self.assertIn('SendMessage to "%s"' % address, self.first_task("t2"))
        self.assertIn("a subagent of lead", self.first_task("t2"))
        self.assertEqual(self.seat_of("t2")["spawner_agent"], address)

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
        with mock.patch.object(at, "start_worker", lambda rid, cwd: subprocess.Popen(["true"]).pid):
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
