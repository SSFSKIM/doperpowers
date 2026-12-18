#!/usr/bin/env python3
"""Tests for Phase 2 CLI doors: SpawnThread (--thread, thread-ack, duty, v2 wire gate),
AgentRegistry (registry -), ListEnv (env), StopThread (stop-thread), and SearchSessions
(find --json exit-4 error distinction)."""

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

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "skills", "sminos", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import sminos
import sminos_agent_threads as sat
import sminos_on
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
        self.env = {
            **os.environ,
            "HOME": self.home,
            "SMINOS_HOME": self.sminos_home,
            "SMINOS_HOST": "test-mac",
            "SMINOS_THIN": "0",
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
            extra_env={"SMINOS_THREAD_ACK_GRACE": "0.8"},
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
        self.assertIn("ack_deadline", rec)

        # Mod runs thread-ack -> transitions to call
        rc2, _, err2 = self.run_cli("thread-ack", rid)
        self.assertEqual(rc2, 0, msg=err2)
        rec2 = sat.read(rid)
        self.assertEqual(rec2["answer"], "call")
        self.assertNotIn("ack_deadline", rec2)

        # Wait past ack_grace and run duty(): NO SPAWN_MARK message emitted!
        time.sleep(1.0)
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

    # ---- 2. Remote v2 wire-version gate (Finding #9) ----

    def test_v2_wire_version_gate(self):
        base = {
            "nonce": "0" * 16,
            "org": "testorg",
            "origin": None,
            "by": {"alias": "a", "short": "12345678", "project": "p1", "project_name": "alpha", "machine": "mac"},
        }
        sub_addr = "@p1/%s.sub001" % self.caller_sid
        self.assertTrue(sminos_on.request_whole({**base, "v": 1}))
        self.assertTrue(sminos_on.request_whole({**base, "v": 1, "thread": {"report_to": "@p1/12345678", "by_agent": ""}}))
        self.assertFalse(sminos_on.request_whole({**base, "v": 1, "thread": {"report_to": sub_addr, "by_agent": sub_addr}}))
        self.assertTrue(sminos_on.request_whole({**base, "v": 2, "thread": {"report_to": sub_addr, "by_agent": sub_addr}}))
        self.assertFalse(sminos_on.request_whole({**base, "v": 2}))
        self.assertFalse(sminos_on.request_whole({**base, "v": 2, "thread": {"report_to": "@p1/12345678", "by_agent": ""}}))

    def test_v2_rejected_pre_launch_by_phase1_vm(self):
        # Set up fake enrollment + org directory + fake devcloud that rejects v:2 like Phase 1 VM
        daemon_dir = os.path.join(self.sminos_home, "daemon")
        os.makedirs(daemon_dir, exist_ok=True)
        with open(os.path.join(daemon_dir, "identity.json"), "w") as f:
            json.dump({"org": "org1", "hub": "https://hub.example", "name": "test-mac", "former": {}}, f)
        with open(os.path.join(daemon_dir, "org.json"), "w") as f:
            json.dump({"org": "org1", "at": sminos.now(), "projects": [], "machines": [
                {"name": "test-mac", "retired": False},
                {"name": "old-vm", "retired": False},
            ]}, f)
        # Mark project alpha as carried by org1
        pmeta = os.path.join(self.sminos_home, "projects", self.proj.id, "project.json")
        with open(pmeta) as f:
            pj = json.load(f)
        pj["hub"] = {"org": "org1", "url": "https://hub.example"}
        with open(pmeta, "w") as f:
            json.dump(pj, f)
        with open(os.path.join(self.proj_dir, ".smns"), "w") as f:
            json.dump({"project": "proj-alpha", "name": "alpha", "hub": {"org": "org1", "url": "https://hub.example"}}, f)
        # Set caller record as settled default reach so route_back succeeds
        sminos.records_module().establish(self.caller_sid, {
            **sminos.records_module().default_provenance("hook"),
            "basis": "hook", "source": "hook", "access": sminos.audience_module().DEFAULT_ACCESS, "shares": [], "origin": {"kind": "human"},
        })
        fake_dc = os.path.join(self.tmp, "fake-devcloud")
        write_exec(fake_dc, """#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
if args[:3] == ["vm", "ls", "--json"]:
    print(json.dumps({"vms": [{"name": "old-vm", "state": "running"}]}))
    sys.exit(0)
if args[:2] == ["vm", "ssh"]:
    asked = [a for a in args if a.startswith("--asked-from=")]
    req = json.loads(asked[0].split("=", 1)[1])
    if req.get("v") != 1:
        sys.stderr.write("sminos: spawn: --asked-from is not a request this version reads\\n")
        sys.exit(2)
    sys.exit(0)
sys.exit(1)
""")
        rc, out, err = self.run_cli(
            "spawn", "--thread", "--host", "old-vm", "--cwd", "/tmp/work", "--subagent", "sub009", "--within", "10", "--", "-",
            stdin_text="Run on old vm",
            extra_env={"SMINOS_DEVCLOUD": fake_dc},
        )
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, msg=f"out={out!r} err={err!r}")
        res = json.loads(out.strip())
        self.assertEqual(res["outcome"], "refused")
        self.assertIn("protocol v2", res["reason"])

    # ---- 3. sminos env (ListEnv) ----

    def test_env_lists_hosts_without_new_vm_row(self):
        daemon_dir = os.path.join(self.sminos_home, "daemon")
        os.makedirs(daemon_dir, exist_ok=True)
        with open(os.path.join(daemon_dir, "identity.json"), "w") as f:
            json.dump({"org": "org1", "hub": "https://hub.example", "name": "test-mac", "former": {}}, f)
        with open(os.path.join(daemon_dir, "org.json"), "w") as f:
            json.dump({"org": "org1", "at": sminos.now(), "projects": [], "machines": [
                {"name": "test-mac", "retired": False},
                {"name": "vm-live", "retired": False},
                {"name": "vm-down", "retired": False},
                {"name": "mac-mini", "retired": False},
                {"name": "vm-old", "retired": True},
            ]}, f)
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
        fake_dc = os.path.join(self.tmp, "fake-devcloud")
        write_exec(fake_dc, """#!/usr/bin/env python3
import json, sys
if sys.argv[1:4] == ["vm", "ls", "--json"]:
    print(json.dumps({"vms": [{"name": "vm-live", "state": "running"}, {"name": "vm-down", "state": "stopped"}]}))
    sys.exit(0)
sys.exit(1)
""")
        rc, out, err = self.run_cli("env", extra_env={"SMINOS_DEVCLOUD": fake_dc})
        self.assertEqual(rc, 0, msg=err)
        self.assertNotIn("(a new VM)", out)
        self.assertIn("vm-live", out)
        self.assertIn("vm-down", out)
        self.assertIn("mac-mini", out)
        self.assertNotIn("vm-old", out)
        self.assertIn("devcloud vm up --enroll", out)

        # --include-retired includes retired machine
        rc2, out2, _ = self.run_cli("env", "--include-retired", extra_env={"SMINOS_DEVCLOUD": fake_dc})
        self.assertEqual(rc2, 0)
        self.assertIn("vm-old", out2)

    # ---- 4. sminos registry - (AgentRegistry) ----

    def test_registry_views_and_validation(self):
        # who: self
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"who": "self"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertIn(self.caller_alias, out)
        self.assertIn(self.caller_sid, out)

        # default view: all (lists threads + subagents)
        rc, out, err = self.run_cli("registry", "-", stdin_text="{}")
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("@%s" % self.caller_alias, out)

        # view: channels
        rc, out, err = self.run_cli("registry", "-", stdin_text=json.dumps({"view": "channels"}))
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("no channels", out)

        # Invalid key & conflicting views exit 2
        rc, _, _ = self.run_cli("registry", "-", stdin_text=json.dumps({"bogus": True}))
        self.assertEqual(rc, sminos.EXIT_USAGE)
        rc, _, _ = self.run_cli("registry", "-", stdin_text=json.dumps({"who": "self", "view": "channels"}))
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
        rc, _, _ = self.run_cli("stop-thread", "--mode", "halt", "--", "@all")
        self.assertEqual(rc, sminos.EXIT_USAGE)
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


if __name__ == "__main__":
    unittest.main()
