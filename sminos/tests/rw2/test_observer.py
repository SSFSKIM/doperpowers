"""Proof must survive reordered inputs, wrong readers, and independent failure."""
import json
import os
import socket
import time
import uuid
import unittest

from test_producer import Fixture
import contract
import endpoint_standin


class Proof(Fixture):
    def test_stale_snapshot_cannot_certify_continuity_or_new_connection(self):
        self.terminal()
        self.arm("reattach")
        self.message("snapshot", self.subscribe())
        self.assertNotIn("snapshot", dict(self.finish()["marks"]))
        self.arm("cold-small")
        self.message("snapshot", self.subscribe())
        self.ep.stop()
        self.bind()
        self.ask("reconnected", generation=1)
        self.assertNotIn("snapshot", dict(self.finish()["marks"]))

    def test_exact_request_on_initial_local_pending_snapshot(self):
        self.terminal(remote=False)
        self.arm("notice", path="local")
        request = self.ask("request", engine=self.engine)["request"]
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
            sock.sendall(b"GET /events HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n")
            with sock.makefile("rb") as f:
                while (line := f.readline()) != b"\r\n":
                    self.assertTrue(line)
                self.assertEqual(json.loads(f.readline())["pending"][0]["request"], request)
            self.assertEqual(self.finish()["result"], "pending")

    def test_only_matching_launch_and_operation_can_enter(self):
        self.terminal()
        text = contract.record(2, 0)
        rpc = self.ep.rpc("send", self.project, dict(session=self.engine, text=text))
        self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == rpc["opId"], timeout=10)
        self.arm("send")
        self.ep.send({"t": "rpc", "rpc": rpc})
        self.message("snapshot", self.subscribe())  # service barrier on this socket
        self.assertNotIn("receive", dict(self.finish()["marks"]))
        self.barrier = uuid.uuid4().hex + ":A/send:macos/relay/quick#2"
        self.ask("arm", barrier=self.barrier, engine=self.engine, hold=None,
                 opId=endpoint_standin.b64url(os.urandom(18)))
        bad = self.ep.rpc("send", self.project, dict(session=self.engine, text=text))
        self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == bad["opId"], timeout=10)
        self.assertNotEqual(self.finish()["result"], "entered")

    def test_request_replayed_in_pending_set_after_restart(self):
        self.terminal()
        self.arm("notice")
        request = self.ask("request", engine=self.engine)["request"]
        self.message("raised")
        self.ep.stop()
        self.bind()
        self.ask("reconnected", generation=1)
        self.ep.wait(lambda f: f["t"] == "pending" and any(q.get("request") == request for q in f["raised"]), timeout=10)
        self.assertEqual(self.finish()["result"], "pending")

    def test_fresh_range_is_not_a_repeat(self):
        self.terminal()
        self.arm("cold-small")
        self.message("snapshot", self.subscribe())
        self.ask("update", engine=self.engine)
        self.message("snapshot", self.subscribe())
        host = self.finish()
        self.assertEqual((host["reads"], host["repeated"]), (2, 0))

    def test_null_peer_binding_cannot_spawn(self):
        r = self.ask("start", **self.args)
        self.ask("peer", ordinal=2, engine=None, alias=None, fails=True)
        self.assertFalse((self.home / "seats").exists())
        self.assertTrue(r["project"])

    def test_unverified_build_refused(self):
        self.ep.build = "not-a-recognized-launch"
        self.ep.write_rl10()
        self.ask("start", **self.args, fails=True)
        self.assertFalse(self.ep.hellos)

    def test_malformed_rpc_shape_does_not_disconnect(self):
        self.terminal()
        before = len(self.ep.hellos)
        self.ep.rpc("send", self.project, None)
        self.message("snapshot", self.subscribe())
        self.assertEqual(len(self.ep.hellos), before)

    def test_child_cannot_satisfy_parent_page(self):
        self.terminal("long")
        child = self.ask("child", engine=self.engine)["agent"]
        sub = endpoint_standin.b64url(uuid.uuid4().bytes)
        self.ep.send(dict(t="subscribe", project=self.project, session=self.engine, sub=sub, agentId=child))
        anchor = self.message("snapshot", sub)["body"]["rows"][0]["uuid"]
        self.arm("older")
        self.ep.send(dict(t="rows", project=self.project, sub=sub, before=anchor, limit=3))
        self.assertEqual(len(self.message("rows", sub)["body"]["rows"]), 3)
        self.assertEqual(self.finish()["result"], "unknown")

    def test_local_history_does_not_claim_disk_from_an_unrelated_events_snapshot(self):
        self.terminal(remote=False)
        self.ask("child", engine=self.engine)
        self.arm("child", path="local")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
            sock.sendall(b"GET /events HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n")
            with sock.makefile("rb") as f:
                while (line := f.readline()) != b"\r\n":
                    self.assertTrue(line)
                self.assertTrue(f.readline())
            self.assertEqual(self.finish()["result"], "unknown")

    def test_cancel_interrupts_a_blocked_mod_even_under_its_lock(self):
        import tempfile
        import threading
        from pathlib import Path
        from terminal import Terminal

        with tempfile.TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as server:
            term = Terminal({"HOME": tmp, "SMINOS_HOME": tmp}, tmp, str(uuid.uuid4()), 1, "small",
                            lambda *args: None)
            term.nonce = "fixture"
            Path(term.sock).parent.mkdir()
            server.settimeout(4)
            server.bind(term.sock)
            server.listen()
            errors = []

            def post():
                with term.lock:
                    try:
                        term._post({"type": "heartbeat"})
                    except OSError:
                        errors.append(True)

            worker = threading.Thread(target=post, daemon=True)
            worker.start()
            with server.accept()[0]:
                term.cancel()
                worker.join(2)
                self.assertFalse(worker.is_alive())
                self.assertTrue(errors)
                self.assertRaises(OSError, term._post, {"type": "heartbeat"})

    def test_intake_before_arm_blocks_absence_until_complete(self):
        from pathlib import Path
        start = self.ask("start", **{**self.args, "rl10Path": None, "member": None})
        root = Path(start["cwd"]).parent
        self.engine = self.ask("terminal", ordinal=2, size="small")["engine"]
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(5)
            sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
            sock.sendall(b"POST /command HTTP/1.1\r\nHost: fixture\r\nContent-Length: 192\r\n\r\n")
            end = time.monotonic() + 3
            while not list(root.glob("work-*")):
                self.assertLess(time.monotonic(), end)
                time.sleep(.01)
            self.arm("old-peer", path="local")
            self.assertNotIn("verified", dict(self.finish()["marks"]))

    def test_release_failure_is_reportable_and_retires_the_gate(self):
        import producer
        machine = producer.Producer()
        self.addCleanup(machine.close)
        machine.start(**{**self.args, "rl10Path": None, "member": None})
        engine = machine.terminal(1, "small")["engine"]
        first = "f"*32 + ":A/send:local#1"
        machine.arm(first, engine, "reply")
        t = machine.terminals[engine]
        t.held = {"type": "result"}
        machine.attempts[engine].local("error", {})
        t.close()
        status = machine.observe("status", first)
        self.assertEqual(status["fault"], "witness")
        machine.observe("release", first)
        self.assertEqual(machine.observe("finish", first)["executor"]["result"], "failed")
        self.assertFalse(machine.attempts)
        self.assertIsNone(t.held)

    def test_unproven_replacement_does_not_advance(self):
        self.terminal()
        self.ep.stop()
        self.bind()
        self.ep.build = "0"*16
        self.ep.write_rl10()
        self.ask("reconnected", generation=1, fails=True)

    def test_settle_prearmed_local_owner_receives_admission_before_effect(self):
        self.terminal(remote=False)
        self.arm("settle", path="local")
        rid = self.ask("request", engine=self.engine)["request"]
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(8)
            sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
            body = b'{"by":"maws","behavior":"allow"}'
            sock.sendall((f"POST /requests/{rid}/decision HTTP/1.1\r\nHost: fixture\r\n"
                          f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode() + body)
            self.assertIn(b" 200 ", sock.recv(512))
        deadline = time.monotonic() + 5
        while True:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(5)
                sock.connect(str(self.home / "bridge" / (self.engine + ".sock")))
                sock.sendall(b"GET /requests HTTP/1.1\r\nHost: fixture\r\nConnection: close\r\n\r\n")
                with sock.makefile("rb") as f:
                    if json.loads(f.read().split(b"\r\n\r\n")[1])["settled"]:
                        break
            self.assertLess(time.monotonic(), deadline)
        answer = self.finish()
        self.assertEqual(answer["result"], "settled")
        self.assertEqual(list(dict(answer["marks"])), ["receive", "admit", "effect"])

    def test_final_counts_late_duplicate_steer_without_reassigning_operation(self):
        self.terminal()
        self.ask("stream", engine=self.engine)
        self.arm("steer")
        args = dict(session=self.engine, text=contract.record(2, 0))
        self.ep.rpc("steer", self.project, args)
        self.wait(lambda s: s["entered"] == 1)
        second = self.ep.rpc("steer", self.project, {**args, "text": args["text"][:-1]})
        self.ep.wait(lambda f: f["t"] == "rpc-result" and f.get("opId") == second["opId"], timeout=10)
        report = self.ask("finish", barrier=self.barrier)
        self.assertEqual(report["final"], dict(entered=2, normalized=1, fault="ambiguous"))
        self.assertEqual(report["executor"]["result"], "failed")


class Writer(unittest.TestCase):
    def test_closed_lane_and_delayed_completion(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        harness = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            code = """
import os, queue, sys, time, types, uuid
sys.path[:0] = sys.argv[1:]
import witness, sminos_uplink as u
witness.uplink(u)
trace = witness.ROOT / "wrote"
engine = str(uuid.uuid4())
arm = dict(trace=trace.name, engine=engine, action="subscribe", source="link")
conn = types.SimpleNamespace(write=lambda data: None, provider=True, source=dict(connection="link"),
                             subs={"sub":dict(engine=engine, agent=None, arm=arm)})
events = queue.Queue()
frames = [dict(t="session", message=dict(sub="sub", kind="snapshot", session=engine, body=dict(rows=[])))]
lane = u.SocketLane(conn, events.put, lambda: False)
lane.close()
lane.send(frames)
assert not trace.exists()
lane = u.SocketLane(conn, events.put, lambda: False)
lane.start()
try:
    lane.send(frames)
    tag, batch = events.get(timeout=3)
    when = time.monotonic_ns()
    assert tag == "sent" and not trace.exists()
    for callback in batch:
        callback()
    assert any(int(line.split()[0]) <= when and line.split()[1] == "snapshot" for line in trace.read_text().splitlines())
finally:
    lane.close()
    lane.join(3)
"""
            subprocess.run([sys.executable, "-IBc", code, str(harness / "observe"),
                            str(harness.parents[1] / "skills/sminos/scripts")], cwd=tmp,
                           env=dict(HOME=tmp, RW2_ROOT=tmp, SMINOS_HOME=tmp, PATH=os.defpath),
                           check=True, timeout=10)


class Reader(Fixture):
    def test_two_live_main_readers_need_a_unique_history_target(self):
        self.terminal("long")
        subs = [self.subscribe(), self.subscribe()]
        for sub in subs:
            before = self.message("snapshot", sub)["body"]["rows"][-1]["uuid"]
        self.arm("older")
        self.ep.send(dict(t="rows", project=self.project, sub=subs[0], before=before, limit=32))
        self.message("rows", subs[0])
        result = self.ask("finish", barrier=self.barrier)
        self.assertNotIn("snapshot", dict(result["executor"]["marks"]))
        self.assertEqual(result["final"]["fault"], "ambiguous")
        self.barrier = uuid.uuid4().hex + ":A/older:macos/relay/quick#2"
        self.ask("arm", barrier=self.barrier, engine=self.engine, hold=None, sub=subs[1])
        self.ep.send(dict(t="rows", project=self.project, sub=subs[1], before=before, limit=32))
        self.message("rows", subs[1])
        self.assertEqual(self.finish()["result"], "observed")
