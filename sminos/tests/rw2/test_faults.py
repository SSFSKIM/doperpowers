"""Races and negative controls run through the same controller as RW1."""
import json
from pathlib import Path
import time
import uuid

from test_producer import Fixture
import contract
import endpoint_standin


class Faults(Fixture):
    def test_independent_barriers_and_targets(self):
        self.terminal()
        a = self.engine
        self.arm("cold-small", "snapshot")
        first = self.barrier
        sub = self.subscribe()
        self.wait(lambda s: s["held"])
        self.engine = self.ask("terminal", ordinal=2, size="small")["engine"]
        self.listed()
        self.arm("notice")
        self.ask("request", engine=self.engine)
        self.message("raised")
        self.assertEqual(self.finish()["result"], "pending")
        self.barrier = first
        self.assertEqual(self.ask("status", barrier=first)["snapshots"], 0)
        self.ask("release", barrier=first)
        self.engine = a
        self.message("snapshot", sub)
        self.assertEqual(self.finish()["result"], "observed")

    def test_distinguish_queued_dispatch_from_first_bridge_line(self):
        self.terminal()
        for stage in ("dispatch", "bridge"):
            self.ask("delay", engine=self.engine, stage=stage, ms=75)
            self.arm("cold-small")
            self.message("snapshot", self.subscribe())
            marks = dict(self.finish()["marks"])
            early = marks["dispatch"]-marks["socketRead"]
            late = marks["firstSnapshot"]-marks["bridgeConnect"]
            self.assertGreaterEqual(early if stage == "dispatch" else late, 74)

    def test_wake_after_idle_process_exit(self):
        r = self.ask("start", **self.args)
        self.project = r["project"]
        child = self.ask("peer", ordinal=2)
        self.engine = child["engine"]
        self.listed()
        self.assertEqual(self.ask("releaseProbe", engine=self.engine), {"released": False})
        self.ask("idleExit", engine=self.engine)
        self.ep.verdict = "peer"
        self.ep.reach_verdict = "deliver"
        now = endpoint_standin.iso()
        sender, member, mid = str(uuid.uuid4()), "a"*32, uuid.uuid4().hex
        event = dict(ts=now, writer="other/" + sender, session=sender, seq=1, kind="say", msg_id=mid,
                     to=[dict(session=self.engine, alias=child["alias"])], text=contract.record(2, 0),
                     created=now)
        event["from"] = "other"
        self.ep.events(self.project, [self.ep.arriving(event, signer=dict(
            kind="machine", ref="other-machine", name="other", keyId="k-other"), owners=[dict(id=member, email="fixture@example.invalid")])])
        state = Path(r["cwd"]).parent / "jobs"
        inbox = state / "inputs" / self.engine
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            # The engine opens the capture before flushing a newline-terminated frame.
            if inbox.exists() and mid.encode() in inbox.read_bytes().rpartition(b"\n")[0]:
                break
            time.sleep(.05)
        else:
            self.fail("the daemon did not deliver to the woken inbox")
        calls = [json.loads(line)["argv"] for line in (state / "calls.log").read_text().splitlines()]
        self.assertEqual(sum(c == ["--bg", "--resume", self.engine] for c in calls), 1)
        self.assertEqual(inbox.read_bytes().count(mid.encode()), 1)

    def test_audit_disallows_a_real_change_or_unanswered_delivery(self):
        self.terminal()
        self.arm("old-peer")
        rpc = self.ep.rpc("send", self.project, {"session": self.engine, "text": contract.record(2, 0)})
        self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == rpc["opId"], timeout=15)
        self.assertNotIn("verified", dict(self.finish()["marks"]))
        self.engine = self.ask("terminal", ordinal=0, size="small")["engine"]
        self.listed()
        self.barrier = uuid.uuid4().hex + ":A/revoked:macos/relay/quick#0"
        self.ask("arm", barrier=self.barrier, engine=self.engine, hold=None)
        answer = self.finish()
        self.assertEqual([k for k, _ in answer["marks"]], ["audit", "verified"])
        self.assertEqual(answer["hops"]["bridge"], "na")

    def test_distinct_older_range_and_child(self):
        self.terminal("long")
        child = self.ask("child", engine=self.engine)["agent"]
        sub = self.subscribe()
        before = self.message("snapshot", sub)["body"]["rows"][-1]["uuid"]
        self.arm("older")
        self.ep.send(dict(t="rows", project=self.project, sub=sub, before=before, limit=32))
        self.assertEqual(len(self.message("rows", sub)["body"]["rows"]), 32)
        evidence = self.finish()
        self.assertEqual((evidence["reads"], evidence["result"]), (1, "observed"))
        self.arm("child")
        childsub = endpoint_standin.b64url(uuid.uuid4().bytes)
        self.ep.send(dict(t="subscribe", project=self.project, session=self.engine, sub=childsub, agentId=child))
        rows = self.message("snapshot", childsub)["body"]["rows"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(self.finish()["result"], "observed")

    def test_paired_pin_and_seat_identity(self):
        import contextlib
        import subprocess
        import sys
        import tempfile
        import peer
        self.terminal()
        self.ask("spawnOn", caller=self.engine, machine="other", ref=peer.TARGET,
                 cwd=str(self.poison), project="elsewhere", fails=True)
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp, contextlib.ExitStack() as stack:
            barrier = "a"*32 + ":peer/spawn:macos/relay/quick#1"
            rig = peer.Rig(contract.trial(barrier)[0], barrier, 1)
            root = Path(tmp).resolve()
            rig.sender = peer.Profile(root, "mac-a", barrier, True)
            rig.target = peer.Profile(root, "mac-b", barrier, True)
            stack.callback(rig.sender.call, "cleanup")
            stack.callback(rig.target.call, "cleanup")
            rig.listen(root, stack)
            caller = rig.sender.call("spawn", remote=False, alias="caller", task="caller")["sid"]
            rig.mirror(rig.sender, rig.target, caller)
            from test_spawn import bind_profile, publish
            rig.sender.call("project", remote=True, org=peer.org(True, str(rig.target.repo)))
            bind_profile(rig.sender)
            publish(rig.sender, caller)

            def run(profile, *args):
                cmd = [sys.executable, "-IB", str(Path(__file__).with_name("spawn.py")), *args]
                return subprocess.run(cmd, env=profile.env, cwd=profile.repo, capture_output=True, timeout=20)

            self.assertNotEqual(run(rig.sender, "on", caller, "mac-b", peer.CALLER,
                                    str(rig.target.repo), "proj-alpha").returncode, 0)
            result = run(rig.sender, "on", caller, "mac-b", peer.TARGET, str(rig.target.repo), "proj-alpha")
            self.assertEqual(result.returncode, 0)
            pair = json.loads(result.stdout)
            self.assertNotEqual(run(rig.target, "attach", pair["engine"], "wrong").returncode, 0)
            attached = run(rig.target, "attach", pair["engine"], pair["alias"])
            self.assertEqual(json.loads(attached.stdout), pair)

    def test_local_send_and_wrong_command_does_not_certify_another_action(self):
        import http.client
        import socket
        self.terminal(remote=False)
        self.arm("send", path="local")

        def request(url, body=None):
            s = socket.socket(socket.AF_UNIX)
            with s:
                s.settimeout(8)
                s.connect(str(self.home / "bridge" / (self.engine + ".sock")))
                c = http.client.HTTPConnection("bridge")
                c.sock = s
                c.request("POST" if body else "GET", url, json.dumps(body) if body else None)
                with c.getresponse() as r:
                    return json.loads(r.read())

        launch = request("/status")["launch"]
        command = dict(op="deliver", text=contract.record(2, 0), launch=launch, key=dict(writer="maws/scratch", seq=1))
        self.assertTrue(request("/command?wait=5000", command)["ok"])
        self.wait(lambda s: s["entered"])
        host = self.finish()
        self.assertEqual(host["result"], "entered")
        self.assertGreater(host["wireBytes"], 256)
        self.ask("stream", engine=self.engine)
        self.arm("steer", path="local")
        command["key"]["seq"] += 1
        self.assertTrue(request("/command?wait=5000", command)["ok"])
        self.wait(lambda s: s["entered"])
        self.assertNotEqual(self.finish()["result"], "steered")

    def test_stopped_is_not_a_turn_interrupt(self):
        self.terminal()
        self.ask("stopProbe", engine=self.engine, fails=True)
        peer = self.ask("peer", ordinal=2)
        self.engine = peer["engine"]
        self.listed()
        self.assertEqual(self.ask("stopProbe", engine=self.engine), {"stopped": True, "eligible": True})
        self.arm("resume-send")
        self.assertEqual(self.ask("stopStatus", engine=self.engine),
                         {"running": False, "entered": 0, "resumes": 0})
        self.assertEqual(self.finish()["result"], "unknown")

    def test_overflow_one_subscribed_reader(self):
        self.terminal()
        sub = self.subscribe()
        self.message("snapshot", sub)
        burst = self.ask("overflow", engine=self.engine)
        self.assertTrue(burst["success"])
        self.assertEqual(burst["reader"], sub)
        self.assertGreater(burst["bytes"], 2*1024*1024)
        self.message("row", sub)
        self.assertEqual(burst["count"], 16384)
        total = sum(len(json.dumps(f["message"], separators=(",", ":")).encode())
                    for f in self.ep.frames("session")
                    if f["message"]["kind"] == "chunk" and f["message"]["sub"] == sub)
        self.assertEqual(burst["bytes"], total)
