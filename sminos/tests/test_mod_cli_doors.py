#!/usr/bin/env python3
"""Tests for Phase 2 CLI doors: SpawnThread (--thread, thread-ack, duty, v2 wire gate),
AgentRegistry (registry -), ListEnv (env), StopThread (stop-thread), and SearchThreads
(find --json exit-4 error distinction)."""

import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))

import argparse
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest import mock

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "skills", "sminos", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import sminos
import sminos_agent_threads as sat
import sminos_peer
import sminos_registry as sreg


MOCK_CLAUDE = """#!/usr/bin/env python3
import json, os, sys, time, uuid
state_dir = os.environ["MOCK_CLAUDE_STATE"]
os.makedirs(state_dir, exist_ok=True)
args = sys.argv[1:]
if "--bg" in args:
    delay = float(os.environ.get("MOCK_CLAUDE_DELAY", "0"))
    if delay > 0:
        time.sleep(delay)
    sid = str(uuid.uuid4())
    short = sid[:8]
    with open(os.path.join(state_dir, "last_launch.json"), "w") as f:
        json.dump({"argv": args, "cwd": os.getcwd(), "sid": sid, "short": short}, f)
    rec = {"id": short, "sessionId": sid, "state": "working", "status": "busy", "cwd": os.getcwd(), "kind": "background", "pid": int(os.environ.get("MOCK_ALIVE_PID", str(os.getpid())))}
    with open(os.path.join(state_dir, short + ".json"), "w") as f:
        json.dump(rec, f)
    print(f"backgrounded · {short}")
    sys.exit(0)
if args[:1] == ["agents"]:
    rows = []
    for name in sorted(os.listdir(state_dir)):
        if name.endswith(".json") and name != "last_launch.json":
            with open(os.path.join(state_dir, name)) as f:
                rows.append(json.load(f))
    if "--json" in args:
        print(json.dumps(rows))
    else:
        for r in rows:
            print(f"{r['id']}  {r['status']}  {r['sessionId']}  {r['cwd']}")
    sys.exit(0)
if args[:1] == ["stop"] and len(args) >= 2:
    target = args[1]
    for name in list(os.listdir(state_dir)):
        if name.endswith(".json") and name != "last_launch.json":
            p = os.path.join(state_dir, name)
            with open(p) as f:
                r = json.load(f)
            if target in (r.get("id"), r.get("sessionId")):
                r["state"] = "exited"; r["status"] = "exited"; r["pid"] = None
                with open(p, "w") as f:
                    json.dump(r, f)
                print(f"Stopped {target}")
                sys.exit(0)
    sys.exit(0)
sys.exit(0)
"""


def write_exec(path, content):
    with open(path, "w") as f:
        f.write(content)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


class ModCliDoorsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="sminos-doors-", dir="/tmp"))
        self.home = os.path.join(self.tmp, "home")
        self.sminos_home = os.path.join(self.home, ".claude", "sminos")
        self.proj_dir = os.path.join(self.tmp, "alpha")
        self.bin_dir = os.path.join(self.tmp, "bin")
        self.mock_state = os.path.join(self.tmp, "mock-claude")
        for d in (self.home, self.sminos_home, self.proj_dir, self.bin_dir, self.mock_state):
            os.makedirs(d, exist_ok=True)
        write_exec(os.path.join(self.bin_dir, "claude"), MOCK_CLAUDE)

        with open(os.path.join(self.proj_dir, ".smns"), "w") as f:
            json.dump({"project": "proj-alpha", "name": "alpha"}, f)
        self.caller_sid = str(uuid.uuid4())
        self.caller_alias = "parent-lead"
        self.orig_env = dict(os.environ)
        self.orig_cwd = os.getcwd()
        os.chdir(self.proj_dir)
        self.env = {
            **os.environ,
            "HOME": self.home,
            "SMINOS_HOME": self.sminos_home,
            "SMINOS_HOST": "test-mac",
            "SMINOS_TASK": os.path.join(os.path.dirname(__file__), "task_standin.py"),
            "MOCK_CLAUDE_STATE": self.mock_state,
            "PATH": self.bin_dir + os.pathsep + os.environ.get("PATH", ""),
            "CLAUDE_CODE_SESSION_ID": self.caller_sid,
            "SMINOS_CLAUDE_BIN": os.path.join(self.bin_dir, "claude"),
            "MOCK_ALIVE_PID": str(os.getpid()),
        }
        os.environ.update(self.env)
        sminos.forget_caches()

        # Register caller as an interactive member in project `alpha`
        self.proj = sminos.seat_project({"cwd": self.proj_dir, "group": "alpha"})
        sminos.project_path(self.proj, "log")
        # Write running interactive engine session record for caller
        sessions_dir = os.path.join(self.home, ".claude", "sessions")
        os.makedirs(sessions_dir, exist_ok=True)
        with open(os.path.join(sessions_dir, "%d.json" % os.getpid()), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": self.caller_sid, "cwd": self.proj_dir,
                       "kind": "interactive", "name": self.caller_alias}, f)
        sminos.lifecycle(self.proj, self.caller_sid, "joined",
                         **sminos.joined_fields(self.caller_alias, "session", self.proj_dir, "", "", "", "", "human",
                                                session=self.caller_sid))
        sminos.forget_caches()

    def tearDown(self):
        os.chdir(self.orig_cwd)
        os.environ.clear()
        os.environ.update(self.orig_env)
        sminos._ADDRESS_HOME.clear()
        sminos.forget_caches()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, stdin_text=None, extra_env=None, cwd=None):
        env = {**self.env, **(extra_env or {})}
        p = subprocess.run(
            [sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), *args],
            input=stdin_text, text=True, capture_output=True, env=env,
            cwd=cwd or self.proj_dir, timeout=30,
        )
        return p.returncode, p.stdout, p.stderr

    # ---- 1. SpawnThread fast-return + two-phase thread-ack ----

    def test_fast_return_acked_skips_duplicate_message(self):
        rc, out, err = self.run_cli(
            "spawn", "--thread", "--alias", "worker-a", "--within", "10", "--", "-",
            stdin_text="Investigate bug #1",
            extra_env={"SMINOS_THREAD_ACK_GRACE": "4"},   # the thread-ack below is a command of its own: it must fit
        )
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        res = json.loads(out.strip())
        self.assertEqual(res["outcome"], "started")
        self.assertEqual(res["alias"], "worker-a")
        rid = res["request"]
        self.assertRegex(rid, r"^[0-9a-f]{16}$")

        # Immediately after fast return, record is pending-ack
        rec = sat.read(rid)
        self.assertEqual(rec["answer"], "pending-ack")
        deadline = rec["ack_deadline"]

        # Mod runs thread-ack -> transitions to call
        rc2, _, err2 = self.run_cli("thread-ack", rid)
        self.assertEqual(rc2, 0, msg=err2)
        rec2 = sat.read(rid)
        self.assertEqual(rec2["answer"], "call")
        self.assertNotIn("ack_deadline", rec2)

        # Wait past ack_grace and run duty(): NO SPAWN_MARK message emitted!
        time.sleep(max(0.0, deadline - time.time()) + 0.2)
        sat.duty()
        events = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]
        self.assertEqual(events, [])

    def test_fast_return_unacked_delivers_fallback_once(self):
        rc, out, err = self.run_cli(
            "spawn", "--thread", "--alias", "worker-b", "--within", "10", "--", "-",
            stdin_text="Run quick check",
            extra_env={"SMINOS_THREAD_ACK_GRACE": "0.3"},
        )
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        res = json.loads(out.strip())
        self.assertEqual(res["outcome"], "started")
        rid = res["request"]

        # Simulate abort: do NOT call thread-ack; wait past grace so worker delivers once
        deadline = time.time() + 5.0
        events = []
        while time.time() < deadline:
            sat.duty()
            sminos.forget_caches()
            events = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]
            if events:
                break
            time.sleep(0.1)
        self.assertEqual(len(events), 1, msg="expected exactly one SPAWN_MARK fallback delivery")
        self.assertIn("SpawnThread", events[0]["text"])
        self.assertIn(rid, events[0]["text"])

        # Late thread-ack returns non-zero and never corrupts answer; second duty() is idempotent
        rc_late, _, _ = self.run_cli("thread-ack", rid)
        self.assertNotEqual(rc_late, 0)
        sat.duty()
        events2 = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]
        self.assertEqual(len(events2), 1)

    def test_slow_spawn_accepted_delivers_once_and_subagent_privacy(self):
        rc, out, err = self.run_cli(
            "spawn", "--thread", "--alias", "worker-c", "--subagent", "sub001", "--within", "0", "--", "-",
            stdin_text="Slow task",
            extra_env={"MOCK_CLAUDE_DELAY": "0.3"},
        )
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        res = json.loads(out.strip())
        self.assertEqual(res["outcome"], "accepted")
        rid = res["request"]

        # Wait for detached worker to finish and deliver SPAWN_MARK addressed to sub001
        deadline = time.time() + 8.0
        events = []
        while time.time() < deadline:
            sat.duty()
            sminos.forget_caches()
            events = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]
            if events:
                break
            time.sleep(0.1)
        self.assertEqual(len(events), 1)
        self.assertEqual(sminos.agent_of(events[0], self.caller_sid), "sub001")
        self.assertTrue(events[0]["text"].startswith(sminos.agent_label("sub001") + "\n"))

        # Check preamble had THREAD_REPORT pointing back to subagent address, and seat privacy gating
        with open(os.path.join(self.mock_state, "last_launch.json")) as f:
            launched = json.load(f)
        prompt_arg = launched["argv"][-1]
        expected_addr = sminos.agent_address(self.proj.id, self.caller_sid, "sub001")
        self.assertIn(expected_addr, prompt_arg)

        # Verify public_seat strips spawner_agent while private member_json exposes by_agent
        sminos.forget_caches()
        seat = next(s for s in sminos.seats("alpha") if s["alias"] == "worker-c")
        self.assertEqual(seat.get("spawner_agent"), expected_addr)
        self.assertNotIn("spawner_agent", sminos.public_seat(seat))
        m = next(m for m in sminos.members(self.proj) if m.alias == "worker-c")
        priv = sminos.member_json(m, self.proj, private=True)
        self.assertEqual(priv.get("by_agent"), expected_addr)
        # When spawnerSession is withheld in non-private org view, by_agent must also be withheld
        m_hidden = m._replace(origin={"kind": "sminos-spawn", "spawnerSession": None}, record=None)
        pub = sminos.member_json(m_hidden, self.proj, private=False)
        self.assertNotIn("by_agent", pub)

    def test_spawn_thread_refusals(self):
        # Empty stdin returns JSON refused
        rc, out, _ = self.run_cli("spawn", "--thread", "--alias", "empty", "--", "-", stdin_text="   \n")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertEqual(json.loads(out)["outcome"], "refused")

        # --host new refused pointing to devcloud vm up --enroll
        rc, out, _ = self.run_cli("spawn", "--thread", "--host", "new", "--", "-", stdin_text="hello")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        d = json.loads(out)
        self.assertEqual(d["outcome"], "refused")
        self.assertIn("devcloud vm up --enroll", d["reason"])

        # Non-member caller refused up front
        rc, out, _ = self.run_cli("spawn", "--thread", "--", "-", stdin_text="hello",
                                  extra_env={"CLAUDE_CODE_SESSION_ID": str(uuid.uuid4())})
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertEqual(json.loads(out)["outcome"], "refused")

    def test_private_hub_caller_needs_an_outcome_stream_before_launch(self):
        smns = os.path.join(self.proj_dir, ".smns")
        sminos.write_json(smns, dict(sminos.json_at(smns), hub={"org": "org-1"}))
        records = sminos.records_module()
        records.establish(self.caller_sid, records.default_provenance("launch"))
        records.set_policy(self.caller_sid, lambda *_: ("private", []))

        rc, out, err = self.run_cli("env", "--json")
        self.assertEqual(rc, 0, err)
        [local] = json.loads(out)["hosts"]
        self.assertFalse(local["start"])
        self.assertIn("private", local["why"])
        rc, out, err = self.run_cli("spawn", "--thread", "--alias", "worker", "--", "-", stdin_text="test")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, err)
        self.assertEqual(json.loads(out), {"outcome": "refused", "reason": local["why"]})
        self.assertFalse(os.path.exists(os.path.join(self.sminos_home, sat.STORE)))
        self.assertFalse(os.path.exists(os.path.join(self.mock_state, "last_launch.json")))

    def pending_outcome(self, agent=""):
        rid = "1234567890abcdef"
        sat.write({"id": rid, "session": self.caller_sid, "project": self.proj.id, "agent": agent,
                   "answer": "message", "created": time.time(), "alias": "worker",
                   "outcome": {"outcome": "refused", "reason": "test"}})
        return rid

    def test_sweep_retries_missing_requester_and_push_without_duplicate_append(self):
        rid = self.pending_outcome()
        with mock.patch.object(sat, "conversation_now", return_value=(None, "moving")):
            sat.duty()
        self.assertIn("moving", sat.read(rid)["tell_error"])
        self.assertNotIn("told", sat.read(rid))

        # First push fails after the append; a second sweep can't yet settle it either.
        with mock.patch.object(sminos, "deliver_next", side_effect=[OSError("busy"), {}]), \
                mock.patch.object(sminos, "nudge_daemon") as nudge:
            for _ in range(2):
                sat.duty()
                self.assertNotIn("told", sat.read(rid))
                self.assertIn("pending", sat.read(rid)["tell_error"])
            self.assertEqual(nudge.call_count, 2)
        [event] = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]

        def push(project, member, due):
            self.assertTrue(due)
            sminos.delivered_settle(project, member.session, event["writer"], event["seq"])
            return {"outcomes": [(event, "sent")], "pending": 0, "delivered": 1}

        with mock.patch.object(sminos, "deliver_next", side_effect=push):
            sat.duty()
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertNotIn("tell_error", sat.read(rid))
        self.assertEqual([e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid], [event])

    def move_caller(self, project, name):
        sid = self.caller_sid
        dest = sminos.make_project("proj-" + name, name, "", self.proj_dir)
        sminos.project_path(dest, "log")
        sminos.write_override(sid, dest.id)
        sminos.retire_moved(project, sid, dest)
        sminos.lifecycle(dest, sid, "joined", **sminos.joined_fields(
            self.caller_alias, "session", self.proj_dir, "", "", "", "", "human", session=sid))
        sminos.forget_caches()
        return dest

    def test_recovery_settles_in_original_log_after_requester_moves(self):
        sid, rid = self.caller_sid, self.pending_outcome()
        writer = sminos.writer_id(sid)
        recipient = [{"session": sid, "alias": self.caller_alias}]
        # The append site is persisted before the write, even if the worker dies before saving its seq.
        sat.update(rid, lambda rec: rec.update(tell_logs=[self.proj.id]))
        event = sminos.log_append(self.proj, writer, "say", **{
            "from": self.caller_alias, "to": recipient, "text": "original outcome", sminos.SPAWN_MARK: rid})
        # The worker died before pushing; the same writer/seq in beta is unrelated.
        beta = self.move_caller(self.proj, "beta")
        other = sminos.log_append(beta, writer, "say", **{
            "from": self.caller_alias, "to": recipient, "text": "unrelated", sminos.SPAWN_MARK: "aaaaaaaaaaaaaaaa"})
        self.assertEqual(event["seq"], other["seq"])
        sminos.delivered_settle(beta, sid, writer, other["seq"])
        sminos.forget_caches()
        self.assertIsNone(sminos.member_row(self.proj, sid))
        self.assertEqual(sat.conversation_now(sat.read(rid))[0].id, beta.id)

        # With no inbox available a moved membership is not proof of delivery.
        with mock.patch.object(sminos, "nudge_daemon"):
            sat.duty()
        self.assertNotIn("told", sat.read(rid))
        self.assertIn("pending", sat.read(rid)["tell_error"])
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.duty()
        self.assertEqual(push.call_count, 1)
        self.assertIn("original outcome", push.call_args.args[2])
        self.assertTrue(sminos.settled_already(self.proj, sid, writer, event["seq"]))
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(beta)))

    def interrupted_outcome(self, rid, project):
        with mock.patch.object(sminos, "deliver_next", side_effect=SystemExit), self.assertRaises(SystemExit):
            sat.sweep_one(rid)
        [event] = [e for e in sminos.log_read(project) if e.get(sminos.SPAWN_MARK) == rid]
        return event

    def continue_caller(self):
        successor = str(uuid.uuid4())
        session_file = os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid())
        sminos.write_json(session_file, dict(sminos.json_at(session_file), sessionId=successor))
        sminos.lifecycle(self.proj, self.caller_sid, "retired", reason="continued", to=successor)
        sminos.lifecycle(self.proj, successor, "joined", **sminos.joined_fields(
            self.caller_alias, "session", self.proj_dir, "", "", "", "", "human", session=successor))
        sminos.forget_caches()
        self.assertIn(self.caller_sid, sminos.member_row(self.proj, successor).former)
        return successor

    def test_daemonless_spawn_recovers_pending_request_from_before_clear(self):
        rid = self.pending_outcome()
        successor = self.continue_caller()
        args = sminos.build_parser().parse_args(["spawn", "--thread", "--alias", "other", "--", "next task"])
        sminos.normalize_spawn_args(args)
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=successor), \
                mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push, \
                mock.patch.object(sat, "start_worker", side_effect=OSError("busy")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            sat.cmd_thread(args)
        push.assert_called_once()
        self.assertEqual(push.call_args.args[1], successor)
        self.assertIn(rid, push.call_args.args[2])
        self.assertIn("told", sat.read(rid))

    def test_outcome_follows_clear_then_move_without_former_in_new_project(self):
        rid = self.pending_outcome()
        original = self.caller_sid
        self.caller_sid = self.continue_caller()
        beta = self.move_caller(self.proj, "beta")
        self.assertNotIn(original, sminos.member_row(beta, self.caller_sid).former)
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertEqual(push.call_args.args[1], self.caller_sid)
        self.assertEqual(push.call_args.args[4].id, beta.id)
        self.assertIn("told", sat.read(rid))

    def test_landed_intermediate_outcome_survives_clear_and_move_across_projects(self):
        rid = self.pending_outcome()
        self.caller_sid = self.continue_caller()
        event = self.interrupted_outcome(rid, self.proj)
        # A -> B in alpha, B -> C in beta, C moves to gamma. Neither C nor A knows B there.
        alpha, middle = self.proj, self.caller_sid
        self.proj = self.move_caller(alpha, "beta")
        self.caller_sid = self.continue_caller()
        gamma = self.move_caller(self.proj, "gamma")
        with mock.patch.object(sminos, "frame_landed", return_value=True), \
                mock.patch.object(sminos, "deliver_next") as push:
            sat.sweep_one(rid)
        push.assert_not_called()
        self.assertTrue(sminos.settled_already(alpha, middle, event["writer"], event["seq"]))
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(gamma)))

    def test_outcome_follows_clear_and_retry_prefers_the_successor_event(self):
        rid = self.pending_outcome()
        self.interrupted_outcome(rid, self.proj)
        successor = self.continue_caller()
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            # A second crash, this time after appending to the successor, must not cause a third append.
            with mock.patch.object(sminos, "deliver_next", side_effect=SystemExit), self.assertRaises(SystemExit):
                sat.sweep_one(rid)
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertEqual(push.call_args.args[1], successor)
        self.assertIn(rid, push.call_args.args[2])
        events = [e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid]
        self.assertEqual(len(events), 2)
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(push.call_args.args[3])})

    def test_recorded_during_clear_is_not_a_push(self):
        rid = self.pending_outcome()
        push_event = sminos.push_event

        def race(*args, **kwargs):
            self.continue_caller()
            return push_event(*args, **kwargs)

        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos, "push_event", side_effect=race):
            sat.sweep_one(rid)
        self.assertNotIn("told", sat.read(rid))
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertNotEqual(push.call_args.args[1], self.caller_sid)
        self.assertIn(rid, push.call_args.args[2])
        self.assertIn("told", sat.read(rid))

    def test_outcome_already_landed_before_clear_is_not_repeated(self):
        rid = self.pending_outcome()
        event = self.interrupted_outcome(rid, self.proj)
        sminos.delivered_settle(self.proj, self.caller_sid, event["writer"], event["seq"])
        self.continue_caller()
        with mock.patch.object(sminos, "frame_landed", return_value=True), \
                mock.patch.object(sminos, "deliver_next") as deliver:
            sat.sweep_one(rid)
        deliver.assert_not_called()
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertEqual([e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid], [event])

    def test_frame_landed_before_settlement_prevents_transfer_after_clear(self):
        rid = self.pending_outcome()
        event = self.interrupted_outcome(rid, self.proj)
        self.continue_caller()
        with mock.patch.object(sminos, "frame_landed", return_value=True), \
                mock.patch.object(sminos, "deliver_next") as deliver:
            sat.sweep_one(rid)
        deliver.assert_not_called()
        self.assertTrue(sminos.settled_already(self.proj, self.caller_sid, event["writer"], event["seq"]))
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertEqual([e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid], [event])

    def test_subagent_outcome_never_follows_clear(self):
        rid = self.pending_outcome(agent="sub001")
        event = self.interrupted_outcome(rid, self.proj)
        self.continue_caller()
        with mock.patch.object(sminos, "deliver_next") as deliver:
            sat.sweep_one(rid)
        deliver.assert_not_called()
        self.assertNotIn("told", sat.read(rid))
        self.assertEqual([e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid], [event])

    def test_recover_in_intermediate_log_even_if_append_never_returned(self):
        rid = self.pending_outcome()
        beta = self.move_caller(self.proj, "beta")
        append = sminos.log_append

        def crash(*args, **kwargs):
            append(*args, **kwargs)
            raise KeyboardInterrupt

        with mock.patch.object(sminos, "log_append", side_effect=crash), self.assertRaises(KeyboardInterrupt):
            sat.sweep_one(rid)
        [event] = [e for e in sminos.log_read(beta) if e.get(sminos.SPAWN_MARK) == rid]
        gamma = self.move_caller(beta, "gamma")
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertEqual(push.call_args.args[4].id, beta.id)
        self.assertTrue(sminos.settled_already(beta, self.caller_sid, event["writer"], event["seq"]))
        self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(gamma)))
        self.assertIn("told", sat.read(rid))

    def test_missing_intermediate_log_defers_without_a_second_append(self):
        rid = self.pending_outcome()
        beta = self.move_caller(self.proj, "beta")
        event = self.interrupted_outcome(rid, beta)
        gamma = self.move_caller(beta, "gamma")
        os.remove(os.path.join(beta.home, "project.json"))
        sminos.forget_caches()
        sat.sweep_one(rid)
        rec = sat.read(rid)
        self.assertNotIn("told", rec)
        self.assertIn(beta.id, rec["tell_error"])
        self.assertEqual(rec["tell_event"], {"project": beta.id, "writer": event["writer"], "seq": event["seq"]})
        self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(gamma)))

    def test_fresh_outcome_does_not_depend_on_scanning_prior_writer_history(self):
        rid = self.pending_outcome()
        with open(sminos.writer_path(self.proj, "old-host/" + self.caller_sid), "w") as f:
            f.write("{")
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertIn("told", sat.read(rid))

    def test_unrelated_corrupt_writer_cannot_block_outcome_append_or_recovery(self):
        rid = self.pending_outcome()
        with open(sminos.writer_path(self.proj, sminos.writer_id(str(uuid.uuid4()))), "w") as f:
            f.write("{")
        event = self.interrupted_outcome(rid, self.proj)
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertEqual(sat.read(rid)["told"], {"event": sminos.event_ref(event)})
        self.assertEqual([e for e in sminos.log_read(self.proj) if e.get(sminos.SPAWN_MARK) == rid], [event])

    def test_unreadable_or_corrupt_writer_prevents_duplicate_outcome(self):
        rid = self.pending_outcome()
        event = self.interrupted_outcome(rid, self.proj)
        beta = self.move_caller(self.proj, "beta")
        path = sminos.writer_path(self.proj, event["writer"])
        os.rename(path, path + ".saved")
        os.mkdir(path)  # Opening a directory as a file fails even for root.
        for failure in ("unreadable", "corrupt"):
            with self.subTest(failure=failure):
                if failure == "corrupt":
                    os.rmdir(path)
                    with open(path, "w") as f:
                        f.write("{")
                sminos.forget_caches()
                sat.sweep_one(rid)
                self.assertNotIn("told", sat.read(rid))
                self.assertIn(os.path.basename(path), sat.read(rid)["tell_error"])
                self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(beta)))
        os.replace(path + ".saved", path)
        sminos.forget_caches()
        with mock.patch.object(sminos, "socket_ok", return_value=True), \
                mock.patch.object(sminos.control_module(), "push_live") as push:
            sat.sweep_one(rid)
        push.assert_called_once()
        self.assertEqual(push.call_args.args[4].id, self.proj.id)

    def test_recovered_outcome_defers_if_delivery_record_is_unreadable(self):
        sid, rid = self.caller_sid, "1234567890abcdef"
        rec = {"id": rid, "session": sid, "project": self.proj.id, "tell_logs": [self.proj.id]}
        sminos.log_append(self.proj, sminos.writer_id(sid), "say", **{
            "from": self.caller_alias, "to": [{"session": sid, "alias": self.caller_alias}],
            "text": "possibly already delivered", sminos.SPAWN_MARK: rid})
        with open(sminos.project_path(self.proj, "delivered", sid + ".json"), "w") as f:
            f.write("{")
        with mock.patch.object(sminos, "deliver_next") as push:
            self.assertIn("error", sat.tell(rec))
        push.assert_not_called()

    def test_recovered_queued_outcome_nudges_daemon_without_requeueing(self):
        rid = self.pending_outcome()
        with mock.patch.object(sminos, "waits_for_head", return_value=True), \
                mock.patch.object(sminos, "nudge_daemon", side_effect=SystemExit), self.assertRaises(SystemExit):
            sat.sweep_one(rid)
        with mock.patch.object(sminos, "nudge_daemon") as nudge:
            sat.sweep_one(rid)
        nudge.assert_called_once()
        self.assertEqual(sat.read(rid)["told"], {"event": None, "owed": True})
        self.assertFalse(any(e.get(sminos.SPAWN_MARK) == rid for e in sminos.log_read(self.proj)))

    def test_recovered_remote_outcome_nudges_daemon(self):
        rid = self.pending_outcome()
        self.interrupted_outcome(rid, self.proj)
        recipient = sminos.member_row(self.proj, self.caller_sid)._replace(local=False)
        with mock.patch.object(sat, "conversation_now", return_value=(self.proj, recipient)), \
                mock.patch.object(sminos, "member_row", return_value=recipient), \
                mock.patch.object(sminos, "nudge_daemon") as nudge:
            sat.sweep_one(rid)
        nudge.assert_called_once()
        self.assertEqual(sat.read(rid)["told"], {"event": None, "owed": True})

    def test_reaching_address_avoids_reserved_names_and_ambiguous_shorts(self):
        pid, sid = self.proj.id, self.caller_sid
        with mock.patch.object(sminos, "addresses_session", return_value=True):
            for alias in ("org", "here", "self", "parent", "MAIN"):
                self.assertEqual(sat.reaching_address(pid, pid, alias, sid, "job"), "@%s/%s" % (pid, alias))
            for alias in ("all", "log", "ALL", "LOG"):
                self.assertEqual(sat.reaching_address(pid, pid, alias, sid, "job"), "@%s/%s" % (pid, sid[:8]))
        with mock.patch.object(sminos, "addresses_session", side_effect=[False, True]):
            self.assertEqual(sat.reaching_address(pid, pid, "worker", sid, "job"), "@%s/%s" % (pid, sid[:8]))
        with mock.patch.object(sminos, "addresses_session", return_value=False):
            self.assertEqual(sat.reaching_address(pid, pid, "worker", sid, "job"), "@%s/%s" % (pid, sid))

    def test_spawn_results_report_partial_placement_and_older_remote(self):
        rec = {"alias": "worker", "session": self.caller_sid, "project": self.proj.id, "task": "test",
               "cwd": self.proj_dir, "channel": ["desk", "room", "lobby"], "report_to": "@" + self.caller_sid[:8]}
        placements = [{"id": "desk", "state": "applied", "why": ""},
                      {"id": "room", "state": "refused", "why": "limit"},
                      {"id": "lobby", "state": "failed", "why": "identity"}]
        sid = str(uuid.uuid4())
        done = {"alias": "worker", "session": sid, "short": "job-id", "cwd": self.proj_dir,
                "project": self.proj, "channels": placements, "note": "previous note"}
        with mock.patch.object(sminos, "spawn_here", return_value=done):
            local = sat.launch(rec)
        self.assertIn("previous note", local["note"])
        remote = {**done, "project": {"id": self.proj.id, "name": "alpha"}, "machine": "vm"}

        def spawn_on(a, track, thread, *, op_id, on_dispatch):
            track["spawned"] = remote

        with mock.patch.object(sminos_peer, "spawn_on", side_effect=spawn_on):
            there = sat.launch_on({**rec, "on": "vm", "id": "0123456789abcdef"})
            del remote["channels"]
            old = sat.launch_on({**rec, "on": "vm", "id": "0123456789abcdef"})
        for result in (local, there):
            with self.subTest(result=result):
                self.assertEqual(result["short"], sid[:8])
                self.assertEqual(result["channels"], ["desk"])
                for entry in placements[1:]:
                    self.assertIn(entry["id"], result["note"])
                    self.assertIn(sminos.channels_module().placement_words(entry["state"], entry["why"]), result["note"])
        self.assertIn("--channel", old["note"])

    # ---- 2. Remote v2 wire-version gate (Finding #9) ----

    # ---- 3. sminos env (ListEnv — hub-only live presence, Phase 3) ----

    def test_env_lists_hub_presence_hosts_without_devcloud_subprocess(self):
        daemon_dir = os.path.join(self.sminos_home, "daemon")
        os.makedirs(daemon_dir, exist_ok=True)
        with open(os.path.join(daemon_dir, "identity.json"), "w") as f:
            json.dump({"org": "org1", "hub": "https://hub.example", "name": "test-mac", "former": {}}, f)
        rl10_path = os.path.join(self.tmp, "rl10.json")
        with open(rl10_path, "w") as f:
            json.dump({"socket": os.path.join(self.tmp, "rl10.sock"), "pid": os.getpid(),
                       "build": "test", "token": "a" * 64, "protocol": 1}, f)
        os.chmod(rl10_path, 0o600)
        with open(os.path.join(daemon_dir, "org.json"), "w") as f:
            json.dump({
                "hub_connected": True,
                "at": sminos.now(),
                "projects": [],
                "machines": [
                    {"name": "test-mac", "ref": "ref_self_00000000000001", "online": True, "seen": sminos.now(),
                     "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": True,
                     "ceiling": "auto", "owner_eligible": True, "checkouts": []},
                    {"name": "mac-mini", "ref": "ref_mini_00000000000001", "online": True, "seen": sminos.now(),
                     "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": True,
                     "ceiling": "auto", "owner_eligible": True,
                     # A marketplace clone listed first, as the mini's directory record listed one: never shown.
                     "checkouts": [{"id": self.proj.id, "name": "alpha",
                                    "path": "/Users/new/.claude/plugins/marketplaces/alpha"},
                                   {"id": "proj-beta", "name": "beta",
                                    "path": "/Users/new/.claude/plugins/cache/beta/1.0.0"},
                                   {"id": self.proj.id, "name": "alpha", "path": "/Users/new/Developer/GitHub/alpha"}]},
                    {"name": "vm-live", "ref": "ref_vmlive_000000000001", "online": True, "seen": sminos.now(),
                     "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": True,
                     "ceiling": "bypassPermissions", "owner_eligible": True, "checkouts": []},
                    {"name": "vm-down", "ref": "ref_vmdown_000000000001", "online": False, "seen": "2026-12-19T00:00:00Z"},
                    {"name": "vm-disabled", "ref": "ref_vmdis_0000000000001", "online": True, "seen": sminos.now(),
                     "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": False,
                     "ceiling": "auto", "owner_eligible": True, "checkouts": []},
                    {"name": "vm-ceil", "ref": "ref_vmceil_000000000001", "online": True, "seen": sminos.now(),
                     "endpoint_peer_rpc": True, "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": True,
                     "ceiling": "default", "owner_eligible": True, "checkouts": []},
                    {"name": "vm-old", "online": False, "seen": None, "retired": True},
                ],
            }, f)
        pmeta = os.path.join(self.sminos_home, "projects", self.proj.id, "project.json")
        with open(pmeta) as f:
            pj = json.load(f)
        pj["hub"] = {"org": "org1", "url": "https://hub.example"}
        with open(pmeta, "w") as f:
            json.dump(pj, f)
        with open(os.path.join(self.proj_dir, ".smns"), "w") as f:
            json.dump({"project": "proj-alpha", "name": "alpha", "hub": {"org": "org1", "url": "https://hub.example"}}, f)
        sminos.records_module().establish(self.caller_sid, {
            **sminos.records_module().default_provenance("hook"),
            "basis": "hook", "source": "hook", "access": sminos.audience_module().DEFAULT_ACCESS, "shares": [], "origin": {"kind": "human"},
        })
        os.environ["SMINOS_RL10"] = rl10_path
        sminos.forget_caches()
        with mock.patch.object(sat, "daemon_runs", return_value=True):
            out = sat.env_text(self.caller_sid)
            self.assertNotIn("(a new VM)", out)
            self.assertIn("mac-mini", out)
            self.assertIn("declared checkout for alpha: /Users/new/Developer/GitHub/alpha", out)
            self.assertNotIn("/.claude/plugins/", out)
            self.assertIn("vm-live", out)
            self.assertIn("vm-down", out)
            self.assertIn("vm-disabled", out)
            self.assertIn("vm-ceil", out)
            self.assertNotIn("vm-old", out)
            self.assertIn("devcloud vm ls", out)
            self.assertIn("devcloud vm up --enroll", out)

            out2 = sat.env_text(self.caller_sid, include_retired=True)
            self.assertIn("vm-old", out2)

            _, rows, _ = sat.hosts_view(self.caller_sid)
            self.assertEqual({r["machine"] for r in rows if r["start"]}, {"test-mac", "mac-mini", "vm-live"})
            for row in rows:
                if not row.get("local"):
                    vm, why = sat.locate(row["machine"])
                    self.assertEqual(bool(vm), row["start"], (row, why))

        os.unlink(sminos.org_path())
        sminos.forget_caches()
        self.assertFalse(sat.locate("vm-live")[0])
        with contextlib.redirect_stdout(io.StringIO()) as result, self.assertRaises(SystemExit):
            sat.route_now("vm-live")
        self.assertIn("directory", json.loads(result.getvalue())["reason"])

    def test_background_caller_without_daemon_cannot_spawn_on_any_host(self):
        session_file = os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid())
        sminos.write_json(session_file, dict(sminos.json_at(session_file), kind="bg"))
        rc, out, err = self.run_cli("env", "--json")
        self.assertEqual(rc, 0, err)
        [local] = json.loads(out)["hosts"]
        self.assertFalse(local["start"])
        self.assertFalse(os.path.exists(os.path.join(self.sminos_home, "daemon", "run.lock")))
        rc, out, err = self.run_cli("spawn", "--thread", "--alias", "worker", "--", "-", stdin_text="test")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, err)
        self.assertEqual(local["why"], json.loads(out)["reason"])
        self.assertIn("daemon", local["why"])

    def test_env_requires_session(self):
        for sid in ("", "12345678"):
            rc, _, err = self.run_cli("env", extra_env={"CLAUDE_CODE_SESSION_ID": sid})
            self.assertEqual(rc, sminos.EXIT_USAGE, err)

    def test_active_channels_and_roster_addresses(self):
        channels = sminos.channels_module()
        caller = sminos.member_row(self.proj, self.caller_sid)
        cid = "12345678-0000-8000-8000-000000000000"
        ch = sminos.make_project(cid, "desk", "", "", None)
        sminos.register_if_absent(ch)
        with mock.patch.object(channels, "channels_of", return_value=(cid, "unknown")):
            self.assertEqual(sat.hosts_view(self.caller_sid)[0]["channels"], ["desk", "unknown"])
            with contextlib.redirect_stdout(io.StringIO()) as out:
                sreg.print_self(self.caller_sid)
            self.assertIn("@desk, @unknown", out.getvalue())
        with mock.patch.object(channels, "roster", return_value=[(self.proj, caller)]), \
                mock.patch.object(channels, "lead_of", return_value=(self.proj, caller)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            sreg.print_channels()
        self.assertIn("lead=@" + self.caller_alias, out.getvalue())
        self.assertIn("members: @" + self.caller_alias, out.getvalue())

    # ---- 4. sminos registry - (AgentRegistry) ----

    def test_registry_rejects_invalid_values_and_conflicts(self):
        for invalid in ({"scope": ""}, {"scope": []}, {"scope": [""]}, {"scope": None},
                        {"host": ""}, {"host": []}, {"host": "a,"}, {"host": ",b"}, {"host": None},
                        {"include": ""}, {"include": "busy"}, {"include": True}, {"include": None},
                        {"filter": ""}, {"filter": "   "}, {"filter": ["a"]}, {"filter": None},
                        {"view": "channels"}, {"org": True}, {"here": True}, {"who": "self"},
                        {"subagents_of": "@a"}, {"done": 2}, {"depth": 1}, {"all": True}):
            with self.subTest(invalid=invalid), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                sreg.read_input(json.dumps(invalid))
        for conflict in (
            {"scope": ["org", "alpha"]},
            {"scope": ["channels", "alpha"]},
            {"scope": ["@a", "@b"]},
            {"scope": "self", "host": "local"},
            {"scope": "self", "include": "all"},
            {"scope": "self", "filter": "x"},
            {"scope": "channels", "host": "local"},
            {"scope": "channels", "filter": "x"},
            {"scope": "channels", "include": "stopped"},
            {"scope": "subagents", "host": "local"},
            {"scope": "subagents", "include": "stopped"},
            {"scope": "@a", "host": "local"},
            {"scope": "@a", "include": "stopped"},
        ):
            with self.subTest(conflict=conflict), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                sreg.pick(sreg.read_input(json.dumps(conflict)))

    def test_chat_ref_names_one_event_and_a_short_two_streams_share_is_refused(self):
        log = type("Log", (), {"name": "p", "id": "x"})()
        sid = "e1000e01-0000-4000-8000-0000000000e1"
        ev = [{"writer": "alpha/" + sid, "seq": 1, "kind": "say", "text": "plain"},
              {"writer": "alpha/" + sid + "~0123456789abcdef", "seq": 1, "kind": "say", "text": "streamed"}]

        def read(ref):
            a = argparse.Namespace(ref=ref, json=False, since=None, n=None)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                sminos.chat_read(log, a, ev, ev, lambda e, label: e["text"])
            return out.getvalue()
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as refused:
            read("e1000e01:1")
        self.assertEqual(refused.exception.code, sminos.EXIT_USAGE)
        self.assertIn("alpha/%s~0123456789abcdef:1" % sid, err.getvalue())
        self.assertIn("streamed", read("alpha/%s~0123456789abcdef:1" % sid))
        self.assertIn("plain", read("alpha/%s:1" % sid))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as unknown:
            read("e1000e01:2")
        self.assertEqual(unknown.exception.code, sminos.EXIT_UNKNOWN)

    def test_registry_subagents_filter_keeps_every_matching_agent_whatever_its_state(self):
        with mock.patch.object(sreg, "run") as run:
            sreg.answer("subagents", sreg.read_input('{"scope":"subagents","filter":"Review M2"}'), self.caller_sid)
            run.assert_called_once_with(["list", "--subagents"], words=["Review", "M2"])

        def agent(aid, desc, depth, state):
            return {"agentId": aid, "parentAgentId": None, "depth": depth, "type": "general-purpose", "model": "sonnet",
                    "effort": None, "description": desc, "name": None, "state": state, "source": "disk",
                    "engineStatus": None, "since": None, "seconds": 60, "stoppedBy": None, "tool": None,
                    "quietSeconds": None, "background": False, "waitingOn": [], "worktree": "",
                    "inheritedWorktree": False, "lastWrite": None, "revived": False}
        agents = [agent("a" + "1" * 16, "Execute M2 threads", 0, "running"),
                  agent("a" + "2" * 16, "Review M2 at frontier", 1, "completed"),
                  agent("a" + "3" * 16, "Review M3 at frontier", 1, "completed")]

        class View:
            def __init__(self):
                self.agents, self.notes, self.dir = agents, [], "/x"
            def tree(self, every=False, depth=None):
                return list(agents) if every else agents[:1]
            def active_counts(self):
                return {"running": 1, "waiting": 0, "stalled": 0}
            def recent(self):
                return []
            def done_count(self, ended):
                return 2
            def keep(self):
                pass

        a = sminos.build_parser().parse_args(["list", "--subagents"])
        a.words = ["review", "m2"]
        with mock.patch.object(sminos, "subagents_view", return_value=(View(), {"live": True})), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            a.fn(a)
        text = out.getvalue()
        self.assertIn("those matching 'review m2'", text)
        self.assertIn("a" + "2" * 16, text)
        self.assertNotIn("a" + "1" * 16, text)
        self.assertNotIn("a" + "3" * 16, text)
        self.assertNotIn("--done 10", text)
        self.assertIn("\n  a" + "2" * 16, text)  # flat: no parent above it to indent under
        a.words = ["nothing-here"]
        with mock.patch.object(sminos, "subagents_view", return_value=(View(), {"live": True})), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            a.fn(a)
        self.assertIn("(none matches)", out.getvalue())

    def test_registry_thread_inspection_shows_who_and_subagents(self):
        for target in ("@" + self.caller_alias, "@alpha/" + self.caller_alias, "@" + self.caller_sid[:8]):
            with self.subTest(scope=target):
                rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": target}))
                self.assertEqual(rc, 0, err)
                self.assertIn(self.caller_alias, out)
        tag = "@alpha/" + self.caller_alias
        with mock.patch.object(sreg, "run") as run, contextlib.redirect_stdout(io.StringIO()) as out:
            sreg.answer("thread", sreg.read_input(json.dumps({"scope": tag, "include": "all"})), self.caller_sid)
            run.assert_called_once_with(["list", "--subagents", self.caller_sid, "--all"], words=())
        self.assertIn(self.caller_alias, out.getvalue())

        # Remote thread shows who info + clear note instead of failing
        member = sminos.member_row(self.proj, self.caller_sid)._replace(local=False, machine="other")
        with mock.patch.object(sminos, "resolve_tag", return_value=(self.proj, member)), \
                mock.patch.object(sreg, "run") as run, contextlib.redirect_stdout(io.StringIO()) as out:
            sreg.answer("thread", sreg.read_input(json.dumps({"scope": tag})), self.caller_sid)
            run.assert_not_called()
        self.assertIn("other", out.getvalue())
        self.assertIn("subagents can only be listed on that machine", out.getvalue())

        # A subagent's own address: its thread, and that subagent whatever its state
        agent = "a" + "1" * 16
        with mock.patch.object(sreg, "run") as run, contextlib.redirect_stdout(io.StringIO()) as out:
            sreg.answer("thread", sreg.read_input(json.dumps(
                {"scope": sminos.agent_address(self.proj.id, self.caller_sid, agent)})), self.caller_sid)
            run.assert_called_once_with(["list", "--subagents", self.caller_sid, "--all"], words=(agent,))
        self.assertIn(self.caller_alias, out.getvalue())
        gone = sminos.agent_address(self.proj.id, str(uuid.uuid4()), agent)
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            sreg.answer("thread", sreg.read_input(json.dumps({"scope": gone})), self.caller_sid)
        self.assertIn("is a member here now", err.getvalue())

        # Multiple tags refused
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            sreg.answer("thread", sreg.read_input(json.dumps({"scope": tag + " " + tag})), self.caller_sid)

    def test_registry_scopes_hosts_include_filter_and_channel_resolution(self):
        # Register a declared channel alongside project alpha (channel IDs are UUIDv8)
        ch_id = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1d"
        os.makedirs(os.path.join(sminos.projects_root(), ch_id, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), ch_id, "project.json"),
                          {"project": ch_id, "name": "ops", "remote": "", "root": "", "kind": "channel"})
        sminos.forget_caches()

        # Project scope, channel scope, host: local + machine, include: stopped/all, filter
        with mock.patch.object(sreg, "run") as run:
            sreg.answer("org", sreg.read_input('{"scope":"org","host":["local","mini"],"include":"stopped","filter":"foo bar"}'),
                        self.caller_sid)
            run.assert_called_once_with(["list", "--org", "--here", "--machine", "mini", "--stopped", "--", "foo", "bar"])

        with mock.patch.object(sreg, "run") as run:
            sreg.answer("named", sreg.read_input('{"scope":"alpha","host":"local","include":"all","filter":"foo"}'),
                        self.caller_sid)
            run.assert_called_once_with(["list", "--project", self.proj.id, "--here", "--all", "--", "foo"])

        with mock.patch.object(sreg, "run") as run:
            sreg.answer("named", sreg.read_input('{"scope":"ops","filter":"foo"}'), self.caller_sid)
            run.assert_called_once_with(["list", "--org", "--channel", ch_id, "--", "foo"])

        with mock.patch.object(sreg, "run") as run:
            sreg.answer("threads", sreg.read_input('{"host":"local"}'), self.caller_sid)
            run.assert_called_once_with(["list", "--here"])

        # Mixing project + channel in one scope array is refused
        rc, _, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": ["alpha", "ops"]}))
        self.assertEqual(rc, sminos.EXIT_USAGE)
        self.assertIn("cannot mix projects and channels", err)

        # Ambiguous project/channel name is refused with EXIT_UNKNOWN
        clash_id = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1e"
        os.makedirs(os.path.join(sminos.projects_root(), clash_id, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), clash_id, "project.json"),
                          {"project": clash_id, "name": "alpha", "remote": "", "root": "", "kind": "channel"})
        sminos.forget_caches()
        rc, _, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "alpha"}))
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertIn("ambiguous", err)
        self.assertIn(clash_id[:8], err)

    def test_registry_reads_what_a_model_writes_for_a_channel_a_project_or_several_threads(self):
        ch_id = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1d"
        os.makedirs(os.path.join(sminos.projects_root(), ch_id, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), ch_id, "project.json"),
                          {"project": ch_id, "name": "ops", "remote": "", "root": "", "kind": "channel"})

        def ask(**request):
            return self.run_cli("registry", "-", stdin_text=json.dumps(request))
        # `@<channel>` is how ListEnv prints a channel; a project's id and a name in another letter case are read too.
        rc, out, err = ask(scope="@ops")
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("# ops", out)
        for scope in ("@" + self.proj.id, "@Alpha", "ALPHA"):
            rc, out, err = ask(scope=scope)
            self.assertEqual((rc, err), (0, ""), (scope, out))
            self.assertIn(self.caller_alias, out)
        rc, out, err = ask(scope="@nobody-here")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertIn("no member @nobody-here", err)
        self.assertNotIn("subagent", err)
        # A thread's subagents narrowed by words: the thread is shown still.
        rc, out, err = ask(scope="@" + self.caller_alias, filter="no such work")
        self.assertEqual((rc, err), (0, ""), out)
        # Several names in one filter: the rows any of them matches, said so; none matching is said as before.
        rc, out, err = ask(filter=self.caller_alias + " some-other-thread")
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("(no member matches every word of ", out)
        self.assertIn("@" + self.caller_alias, out)
        rc, out, err = ask(scope="alpha", filter=self.caller_alias + " some-other-thread")
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("(no member matches every word of ", out)
        self.assertIn("@" + self.caller_alias, out)
        # A thread's name several answer to is refused with their addresses, whatever else has that name.
        for sid in ("beef0001-0000-4000-8000-00000000000%d" % i for i in (1, 2)):
            sminos.lifecycle(self.proj, sid, "joined",
                             **sminos.joined_fields("ops", "session", self.proj_dir, "", "", "", "", "human", session=sid))
        rc, out, err = ask(scope="@ops")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out)
        self.assertIn("ambiguous @ops", err)
        rc, out, _ = ask(filter="zzq-one zzq-two")
        self.assertIn('(no member matches "zzq-one zzq-two")', out)

    def test_a_subagents_id_where_a_threads_name_goes_is_told_its_address(self):
        agent = "a1859426deb14d4cd"
        for tag in ("@alpha/" + agent, "@%s/%s" % (uuid.uuid4(), agent)):
            rc, out, err = self.run_cli("say", "--require-session", "--json", "--to", tag, "--", "-", stdin_text="x")
            self.assertEqual(rc, sminos.EXIT_UNKNOWN, (out, err))
            self.assertIn("@<project>/<", json.loads(out)["recipients"][0]["reason"])

    def test_registry_thread_lookup_does_not_reconcile_an_empty_log(self):
        shutil.rmtree(os.path.join(self.proj.home, "log"), ignore_errors=True)
        sminos.forget_caches()
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "@" + self.caller_alias}))
        self.assertEqual(sminos.log_read(self.proj), [], out + err)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)

    def test_discovery_does_not_join_an_unrecorded_live_session_or_migrate(self):
        fork = sminos.sibling_module("sminos_fork")
        for args in (["registry", "-"], ["env"], ["find", "--json", "--read-only", "--", "who knows auth"]):
            with self.subTest(verb=args[0]):
                shutil.rmtree(os.path.join(self.proj.home, "log"), ignore_errors=True)
                sminos.forget_caches()
                with mock.patch.object(fork, "ask_model", return_value=SimpleNamespace(text='{"matches": []}')), \
                        mock.patch.object(sminos, "migrate", wraps=sminos.migrate) as migration, \
                        mock.patch.object(sys, "stdin", io.StringIO("{}")), contextlib.redirect_stdout(io.StringIO()):
                    if args[0] == "find":
                        with self.assertRaises(SystemExit) as done:
                            sminos.main(args)
                        self.assertEqual(done.exception.code, sminos.EXIT_UNKNOWN)
                    else:
                        sminos.main(args)
                self.assertEqual(sminos.log_read(self.proj), [])
                migration.assert_not_called()

    def test_registry_and_spawn_qualify_reserved_alias(self):
        rc, out, err = self.run_cli("spawn", "--thread", "--alias", "here", "--within", "10", "--", "-",
                                    stdin_text="test", extra_env={"SMINOS_THREAD_ACK_GRACE": "10"})
        self.assertEqual(rc, 0, out + err)
        result = json.loads(out)
        self.assertEqual(self.run_cli("thread-ack", result["request"])[0], 0)
        expected = "@%s/here" % self.proj.id
        self.assertEqual(result["address"], expected)
        # The launch stand-in reports a job, not a live engine record. Show the new session as running.
        session_file = os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid())
        sminos.write_json(session_file, dict(sminos.json_at(session_file), sessionId=result["session"], name="here"))
        for request in ({}, {"scope": "self"}):
            with self.subTest(request=request):
                rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps(request),
                                            extra_env={"CLAUDE_CODE_SESSION_ID": result["session"]})
                self.assertEqual(rc, 0, err)
                self.assertIn(expected, out)
                self.assertNotIn("@here", out)

    def test_row_address_qualifies_spaces_and_falls_back_to_full_uuid(self):
        member = sminos.member_row(self.proj, self.caller_sid)._replace(alias="two words")
        qualified = '@"%s/two words"' % self.proj.id
        full = "@%s/%s" % (self.proj.id, self.caller_sid)
        # A reserved alias keeps its project qualifier even if only the full id is unambiguous there;
        # `all` and `log` skip @<proj>/<alias> too so they never collide with @<proj>/all or @<ch>/log.
        with mock.patch.object(sminos, "addresses_session", side_effect=lambda tag, sid: tag in (full, "@" + member.short)):
            self.assertEqual(sminos.row_address(member._replace(alias="here"), self.proj), full)
        short_qual = "@%s/%s" % (self.proj.id, member.short)
        with mock.patch.object(sminos, "addresses_session", return_value=True):
            self.assertEqual(sminos.row_address(member._replace(alias="log"), self.proj), short_qual)
            self.assertEqual(sminos.row_address(member._replace(alias="all"), self.proj), short_qual)
        for expected in (qualified, full):
            with self.subTest(expected=expected), mock.patch.object(
                    sminos, "addresses_session", side_effect=lambda tag, sid: tag in (expected, "@" + sid)):
                self.assertEqual(sminos.row_address(member, self.proj), expected)

    def test_registry_org_filter_names_no_empty_project_and_default_view_says_self_once(self):
        for pid, name in (("proj-empty-one", "empty-one"), ("proj-empty-two", "empty-two")):
            os.makedirs(os.path.join(sminos.projects_root(), pid, "log"), exist_ok=True)
            sminos.write_json(os.path.join(sminos.projects_root(), pid, "project.json"),
                              {"project": pid, "name": name, "remote": "", "root": ""})
        sminos.forget_caches()
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "org", "filter": "zzq-nothing"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertEqual(out.splitlines()[0], '(no member matches "zzq-nothing")')
        self.assertNotIn("empty-one", out)
        self.assertNotIn("alpha", out.splitlines()[0])
        # The rows a filter matches, and no line about the projects that hold none.
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "org", "filter": self.caller_alias}))
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("@%s" % self.caller_alias, out)
        self.assertNotIn("no member", out)
        self.assertNotIn("empty-", out)
        # A matching row that is folded: the line says none is shown, and the count follows.
        folded = str(uuid.uuid4())
        sminos.lifecycle(self.proj, folded, "joined",
                         **sminos.joined_fields("folded-worker", "session", self.proj_dir, "", "", "", "", "human",
                                                session=folded))
        sminos.forget_caches()   # no process runs it: it folds
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "org", "filter": "folded-worker"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertEqual(out.splitlines()[:2], ['(no member shown matches "folded-worker")',
                                                "+1 hidden (stopped, retired, gone) — sminos list --stopped shows "
                                                "stopped; --all shows all"])
        # A named project with no member is still named: the caller picked it.
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "empty-one"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertEqual(out.splitlines()[0], "(no members in empty-one)")

        # The default view: the threads, then the subagent view, which says who the caller is; list's own footer
        # (the same self line and a subagent summary) is not printed before it.
        rc, out, err = self.run_cli("registry", "-", stdin_text="{}")
        self.assertEqual(rc, 0, msg=err)
        self_line = "you: %s [%s]" % (self.caller_alias, self.caller_sid[:8])
        self.assertEqual(out.count(self_line), 1, out)
        self.assertNotIn("— sminos list --subagents\n", out)
        self.assertIn("subagents [", out)

    def test_registry_views_and_validation(self):
        # scope: self
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "self"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertIn(self.caller_alias, out)
        self.assertIn(self.caller_sid, out)

        # default overview (lists threads + subagents)
        rc, out, err = self.run_cli("registry", "-", stdin_text="{}")
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("@%s" % self.caller_alias, out)

        # scope: channels
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "channels"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("no channels", out)

        # scope: subagents
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "subagents"}))
        self.assertEqual(rc, 0, msg=err)

        # Invalid key & conflicting inputs exit 2
        rc, _, _ = self.run_cli("registry", "-", stdin_text=json.dumps({"bogus": True}))
        self.assertEqual(rc, sminos.EXIT_USAGE)
        rc, _, _ = self.run_cli("registry", "-", stdin_text=json.dumps({"scope": "self", "include": "all"}))
        self.assertEqual(rc, sminos.EXIT_USAGE)

    # ---- 5. sminos stop-thread (StopThread, Finding #1) ----

    def test_stop_thread_strict_tag_subagent_exclusion_and_halt_retire(self):
        # Spawn a background child thread `child-1`
        rc, out, err = self.run_cli("spawn", "child-1", "do work")
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        sminos.forget_caches()
        child_seat = next(s for s in sminos.seats("alpha") if s["alias"] == "child-1")
        child_sid = child_seat["current"]

        # 5a. Strict @-tag resolution: @nonexistent-proj/child-1 MUST fail closed (never fall back to seat group!)
        rc, _, err = self.run_cli("stop-thread", "--mode", "halt", "--", "@nonexistent-proj/child-1")
        self.assertNotEqual(rc, 0)
        rc, _, err = self.run_cli("stop-thread", "--mode", "retire", "--", "@nonexistent-proj/child-1")
        self.assertNotEqual(rc, 0)

        # 5b. Subagent caller-self exclusion across ALL spellings!
        for spelling in ("self", self.caller_alias, "@" + self.caller_alias,
                         self.caller_sid[:8], self.caller_sid,
                         "@%s/%s" % (self.proj.name, self.caller_alias)):
            for mode in ("halt", "retire"):
                rc, _, err = self.run_cli("stop-thread", "--mode", mode, "--from-agent", "sub001", "--", spelling)
                self.assertNotEqual(rc, 0, msg=f"subagent must not {mode} parent via {spelling!r}")
                self.assertTrue("subagent" in err.lower() or "not one" in err.lower() or "cannot" in err.lower(),
                                msg=f"unexpected error for {mode} {spelling!r}: {err!r}")

        # 5c. Flag & target validation
        rc, _, _ = self.run_cli("stop-thread", "--mode", "halt", "--purge", "--", "@child-1")
        self.assertEqual(rc, sminos.EXIT_USAGE)
        rc, _, _ = self.run_cli("stop-thread", "--mode", "retire", "--force", "--", "@child-1")
        self.assertEqual(rc, sminos.EXIT_USAGE)
        for bad_target in ("@all", "@alpha/all", "@alpha/ALL", "@alpha/log", "@alpha/LOG", "@_ops/all", "@.release/log", "@alpha/log,", "@alpha/ALL:", "@org;"):
            rc, _, _ = self.run_cli("stop-thread", "--mode", "halt", "--", bad_target)
            self.assertEqual(rc, sminos.EXIT_USAGE, msg=f"stop-thread must refuse {bad_target}")
        rc, _, _ = self.run_cli("stop-thread", "--mode", "halt", "--",
                                sminos.agent_address(self.proj.id, child_sid, "sub001"))
        self.assertEqual(rc, sminos.EXIT_USAGE)

        # 5d. Halt child-1 via @child-1 (with --force since fake claude has no transcript for wake_refusal)
        rc, out, err = self.run_cli("stop-thread", "--mode", "halt", "--force", "--", "@child-1")
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        self.assertIn("halted", out.lower())

        # 5e. Retire child-1 via @child-1
        rc, out, err = self.run_cli("stop-thread", "--mode", "retire", "--", "@child-1")
        self.assertEqual(rc, 0, msg=f"out={out!r} err={err!r}")
        self.assertIn("retired", out.lower())

    # ---- 6. sminos find --json exit-4 scope error vs empty matches (Finding #10) ----

    def test_find_json_distinguishes_invalid_scope_error(self):
        rc, out, err = self.run_cli("find", "--json", "--project", "no-such-project-xyz", "--", "who knows auth")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertEqual(out.strip(), "")
        self.assertTrue(len(err.strip()) > 0)

        # Unified --scope resolves project or channel, rejects unknown/mixed/conflicting scopes
        rc, out, err = self.run_cli("find", "--json", "--read-only", "--scope", "no-such-xyz", "--", "who knows auth")
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertEqual(out.strip(), "")
        self.assertIn("no project or channel", err)

        ch_id = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1f"
        os.makedirs(os.path.join(sminos.projects_root(), ch_id, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), ch_id, "project.json"),
                          {"project": ch_id, "name": "ops", "remote": "", "root": "", "kind": "channel"})
        sminos.forget_caches()

        rc, out, err = self.run_cli("find", "--json", "--read-only", "--scope", "alpha", "--scope", "ops", "--", "auth")
        self.assertEqual(rc, sminos.EXIT_USAGE)
        self.assertIn("cannot mix projects and channels", err)

        rc, out, err = self.run_cli("find", "--json", "--read-only", "--scope", "alpha", "--project", "alpha", "--", "auth")
        self.assertEqual(rc, sminos.EXIT_USAGE)

        fork = sminos.sibling_module("sminos_fork")
        for scope_arg in ("alpha", "ops"):
            with self.subTest(scope=scope_arg), mock.patch.object(
                    fork, "ask_model", return_value=SimpleNamespace(text='{"matches": []}')):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as done:
                    sminos.main(["find", "--json", "--read-only", "--scope", scope_arg, "--", "auth"])
                self.assertEqual(done.exception.code, sminos.EXIT_UNKNOWN)
                self.assertEqual(json.loads(buf.getvalue())["matches"], [])


if __name__ == "__main__":
    unittest.main()
