"""Two supervised producers. Only the endpoints, relay and engines are stand-ins."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import Mock, patch

import peer
import rpc_controls
import test_producer as fixture

ep = fixture.endpoint_standin


class Pair(unittest.TestCase):
    def setUp(self):
        def machine(name, ref):
            actor = fixture.Fixture()
            self.addCleanup(lambda: self.assertTrue(actor.doCleanups()))
            actor.setUp()
            actor.ep.identity.update(name=name, ref=ref)
            actor.ep.capabilities = ["peer-rpc"]
            # Match the synthetic peer.org fixture's declared auto ceiling.
            # Nothing configures either machine after its first welcome.
            actor.ep.policy = {"ceiling": "auto", "read_only": False}
            actor.args["machine"] = name
            return actor

        self.source = machine("mac-a", peer.CALLER)
        self.target = machine("mac-b", peer.TARGET)
        self.slot = threading.Lock()
        self.drop = self.drop_first = False
        self.fault = self.during_recovery = None
        self.serve = self.source.ep.serve
        self.source.ep.serve = self.door
        b = self.target.ask("start", **self.target.args)
        self.dest = dict(machine="mac-b", ref=peer.TARGET, cwd=b["cwd"], project=b["project"])
        self.source.args["peerTarget"] = dict(self.dest, org="org-1")
        a = self.source.ask("start", **self.source.args)
        self.directory = directory = peer.org(marker=b["cwd"])
        directory["projects"] = [dict(id=p["project"], kind="hub", name="workstation", retired=False) for p in (a, b)]
        directory["machines"][1]["checkouts"][0]["id"] = b["project"]
        for actor in (self.source, self.target):
            actor.ep.send(directory)
        self.caller = self.source.ask("terminal", ordinal=0, size="small")["engine"]
        self.source.ep.wait_until(lambda: self.caller in self.source.ep.members, timeout=12)
        self.target.ep.wait_until(lambda: a["project"] in self.target.ep.opened()["projects"], timeout=12)
        self.source.ep.wait_until(lambda: self.source.ep.accepted(a["project"]), timeout=12)
        ep.hand(self.source.ep, self.target.ep, str(self.source.home / "cursor"))

    def door(self, conn):
        line = conn.read_line(5)
        if not line:
            return
        hello = json.loads(line)
        if hello["t"] != "peer-hello":
            conn.buf[:0] = (line + "\n").encode()
            return self.serve(conn)
        try:
            if hello["token"] != self.source.ep.token:
                return
            conn.write(dict(t="peer-welcome", ref=peer.CALLER, name="mac-a", capabilities=["peer-caller"]))
            line = conn.read_line(10)
            if not line:  # recovery preflight may decline to send
                return
            req = json.loads(line)
            dest = self.target.ep
            op = req["opId"]
            fields = dict(opId=op, opCreated=req["opCreated"], peer=peer.CALLER)
            if self.fault:
                answer = dict(t="peer-result", id=req["id"], opId=op, targetRef=peer.TARGET)
                if self.fault == "refused":
                    conn.write(dict(answer, state="refused", code="read-only"))
                elif self.fault == "wrong-target":
                    conn.write(dict(answer, state="done", targetRef=peer.CALLER))
                else:
                    conn.write(dict(answer, state="done", opId="peer-" + "0"*32))
                return
            with self.slot:
                if req["t"] == "peer-query":
                    # A prior in-progress answer isn't the next query's reply.
                    seen = {id(r) for r in dest.frames("queried")}
                    dest.send(dict(t="query", **fields))
                    answer = dest.wait(lambda r: r["t"] == "queried" and r["opId"] == op
                                       and id(r) not in seen, timeout=15)
                else:
                    nonce = uuid.uuid4().hex
                    dest.send(dict(t="rpc", rpc=dict(**fields, nonce=nonce, machine="mac-b", created=ep.iso(),
                                                    rpc=req["rpc"], args=req["args"], project=req.get("project", ""))))
                    answer = dest.wait(lambda r: r["t"] == "rpc-result" and r["nonce"] == nonce, timeout=20)
            if self.during_recovery and req["t"] == "peer-rpc":
                # Change the real local projection before closing without a reply.
                self.directory["machines"][1].update(self.during_recovery)
                self.source.ep.send(self.directory)
                listing = self.source.home / "daemon/org.json"
                self.source.ep.wait_until(lambda: json.loads(listing.read_bytes())["machines"]
                                          == self.directory["machines"], timeout=10)
                return
            if not self.drop and not (self.drop_first and req["t"] == "peer-rpc"):
                conn.write(dict(answer, t="peer-result", id=req["id"], targetRef=peer.TARGET,
                                state=answer.get("state", "done")))
        finally:
            conn.close()

    def run_slot(self, scene):
        barrier = uuid.uuid4().hex + ":peer/" + scene + ":macos/relay/quick#0"
        if scene != "spawn":
            halt = {"barrier": barrier} if scene in ("stop", "busy-stop") else {}
            child = self.source.ask("rpcSetupHalt" if halt else "spawnOn", caller=self.caller, **self.dest, **halt)
            self.target.ask("peer", ordinal=0, **child)
        plan = self.source.ask("rpcPlan", caller=self.caller, barrier=barrier)["plan"]
        self.target.ask("rpcArm", plan=dict(plan, target=peer.CALLER), fails=True)
        self.target.ask("rpcArm", plan=plan)
        self.target.ask("rpcArm", plan=plan, fails=True)
        if scene.startswith("busy-"):
            self.source.ask("rpcBusy", barrier=barrier)
            self.target.ask("rpcHeld", barrier=barrier)
        self.source.ask("rpcInvoke", barrier=barrier+"bad", fails=True)
        result = self.source.ask("rpcInvoke", barrier=barrier)
        self.source.ask("rpcInvoke", barrier=barrier, fails=True)
        report = self.target.ask("rpcFinish", barrier=barrier)
        if self.fault:
            refused = self.fault == "refused"
            self.assertEqual(result["outcome"], "refused" if refused else "unknown")
            self.assertEqual(result["sender"]["result"], result["outcome"])
            self.assertEqual(result["sender"]["marks"], [])
            self.assertEqual(result["violations"], [] if refused else [self.fault])
            self.assertEqual(report["executor"]["marks"], [])
            self.assertIsNone(report["confirmedSeat"])
            return
        self.assertEqual(report["outcome"], "ok", report)
        self.assertEqual(report["executor"]["barrier"], barrier)
        self.assertEqual(report["executor"]["hops"]["endpoint"], "standin")
        self.assertNotIn("wireBytes", report["executor"])
        self.assertNotIn(self.caller, json.dumps(report))
        self.assertEqual(result["sender"]["barrier"], barrier)
        self.assertEqual(result["sender"]["hops"]["route"], "standin")
        if scene.startswith("busy-"):
            self.assertGreaterEqual(report["holdMs"], 2000)
            self.assertIs(type(report["blockerLeadMs"]), int)
            self.assertGreaterEqual(report["blockerLeadMs"], 0)
        else:
            self.assertIsNone(report["blockerLeadMs"])
        if self.during_recovery:
            self.assertEqual(result["outcome"], "unknown")
            self.assertEqual(result["sender"]["marks"], [])
            self.assertEqual(result["sender"]["interventions"]["retries"], 0)
            self.assertFalse(self.target.ep.frames("queried"))
            self.assertIsNone(result["seat"])
            return result
        if scene == "spawn":
            answer, = self.target.ep.frames("rpc-result")
            self.assertEqual(report["confirmedSeat"], dict(engine=answer["outcome"]["result"]["session"],
                                                           alias=plan["alias"]))
        else:
            self.assertIsNone(report["confirmedSeat"])
        if self.drop:
            self.assertEqual(result["outcome"], "unknown")
            self.assertEqual(result["sender"]["interventions"]["retries"], 1)
            self.assertEqual(result["sender"]["marks"], [])
            return
        self.assertEqual(result["outcome"], "ok", result)
        if self.drop_first:
            queries = self.target.ep.frames("queried")
            self.assertTrue(queries)
            self.assertEqual(result["sender"]["interventions"]["retries"], len(queries))
            self.assertEqual(result["violations"], [])
        row, _ = peer.trial(barrier)
        self.assertEqual([m[0] for m in result["sender"]["marks"]], row["scene"]["marks"])
        self.assertEqual([m[0] for m in report["executor"]["marks"]], row["host"])
        for side in result["sender"], report["executor"]:
            self.assertEqual(side["result"], row["scene"]["effect"])
        if scene == "spawn":
            self.assertEqual(report["confirmedSeat"], result["seat"])
            other = dict(result["seat"], engine=str(uuid.uuid4()))
            refusal = self.target.ask("peer", ordinal=0, **other, fails=True)
            self.assertEqual(refusal["error"], "unconfirmed-rpc-seat")
            self.target.ask("peer", ordinal=0, **result["seat"])

    def test_spawn(self):
        self.run_slot("spawn")

    def test_stop(self):
        self.run_slot("stop")

    def test_retire(self):
        self.run_slot("retire")

    def test_busy_stop(self):
        self.run_slot("busy-stop")

    def test_busy_query(self):
        self.run_slot("busy-query")

    def test_default_seat_still_refuses_ordinary_halt(self):
        failure = self.source.ask("spawnOn", caller=self.caller, **self.dest,
                                  barrier=uuid.uuid4().hex + ":peer/stop:macos/relay/quick#0", fails=True)
        self.assertEqual(failure["error"], "invalid-request")
        self.assertFalse(self.target.ep.frames("rpc-result"))
        child = self.source.ask("spawnOn", caller=self.caller, **self.dest)
        self.target.ask("peer", ordinal=0, **child)
        nonce = uuid.uuid4().hex
        sid = child["engine"]
        # A default launch cannot be woken. The unmodified stop executor
        # must refuse it rather than switching to --force.
        self.target.ep.send(dict(t="rpc", rpc=dict(peer=peer.CALLER, opId="peer-" + uuid.uuid4().hex,
                                 nonce=nonce, machine="mac-b", created=ep.iso(), opCreated=ep.iso(),
                                 rpc="peer.stop", args=dict(session=sid, thread=sid, mode="halt"),
                                 project=self.dest["project"])))
        answer = self.target.ep.wait(lambda r: r["t"] == "rpc-result" and r["nonce"] == nonce, timeout=20)
        self.assertEqual(answer["outcome"]["error"]["code"], "not-wakeable")
        self.source.ask("rpcPlan", caller=self.caller, barrier=uuid.uuid4().hex + ":peer/stop:macos/relay/quick#0",
                        fails=True)

    def test_no_halt_setup_above_projected_ceiling(self):
        directory = peer.org(marker=self.dest["cwd"])
        directory["machines"][1]["ceiling"] = "default"
        directory["machines"][1]["checkouts"][0]["id"] = self.dest["project"]
        directory["projects"][0]["id"] = self.dest["project"]
        self.source.ep.send(directory)
        listing = self.source.home / "daemon/org.json"
        self.source.ep.wait_until(lambda: listing.exists() and
                                  json.loads(listing.read_bytes())["machines"][1]["ceiling"] == "default", timeout=10)
        failure = self.source.ask("rpcSetupHalt", caller=self.caller, **self.dest,
                                  barrier=uuid.uuid4().hex + ":peer/stop:macos/relay/quick#0", fails=True)
        self.assertEqual(failure["error"], "halt-ineligible")
        self.assertFalse(self.target.ep.frames("rpc-result"))

    def test_refused(self):
        self.fault = "refused"
        self.run_slot("spawn")

    def test_wrong_target(self):
        self.fault = "wrong-target"
        self.run_slot("spawn")

    def test_replay(self):
        self.fault = "replay"
        self.run_slot("spawn")

    def test_recovered_success_counts_query(self):
        self.drop_first = True
        self.run_slot("spawn")

    def test_offline_during_recovery(self):
        self.during_recovery = dict(online=False)
        self.assertEqual(self.run_slot("spawn")["violations"], [])

    def test_changed_ref_during_recovery(self):
        self.during_recovery = dict(ref="ref_other_0000000000001")
        self.assertEqual(self.run_slot("spawn")["violations"], ["wrong-target"])

    def test_changed_checkout_during_recovery(self):
        self.during_recovery = dict(checkouts=[dict(path=self.dest["cwd"], id="different-project")])
        self.assertEqual(self.run_slot("spawn")["violations"], ["wrong-target"])

    def test_entry_without_receipt(self):
        self.drop = True
        self.run_slot("spawn")


class Audit(unittest.TestCase):
    """Fake elapsed time, not sleeps: a sender timeout never caps executor observation."""
    def setUp(self):
        slot = self.slot = rpc_controls.Slot.__new__(rpc_controls.Slot)
        slot.source = False
        slot.confirmed_seat = None
        slot.action = "spawn"
        slot.key = "peer:key"
        slot.timer = slot.busy_key = slot.hold_ms = slot.blocker_lead_ms = None
        slot.plan = {"barrier": uuid.uuid4().hex + ":peer/spawn:macos/relay/quick#0"}
        slot.machine = SimpleNamespace(endpoint="standin")
        slot.verify = Mock()
        slot.before = 0
        slot.launches = lambda: 1
        slot.confirmed = Mock()
        self.now = 0

        def advance(seconds):
            self.now += max(seconds, 1)
        self.enterContext(patch.object(rpc_controls, "time", SimpleNamespace(
            monotonic=lambda: self.now, monotonic_ns=lambda: int(self.now*1e9), sleep=advance)))

    def test_late_settlement(self):
        slot = self.slot
        # The effect trace is written BEFORE the ledger answer.
        finished = {slot.key: {"outcome": {"state": "done"}}}
        slot.ledger = lambda: finished if self.now >= 302 else {slot.key: {"at": 0}}
        slot.times = lambda: dict(receive=0, admit=1, **({"effect": 301_000_000_000} if self.now >= 301 else {}))
        report = slot.finish()
        self.assertEqual(report["outcome"], "ok")
        self.assertEqual(report["executor"]["marks"][-1], ["effect", 301000])
        slot.confirmed.assert_called_once_with(finished)

    def test_unsettled_at_expiry(self):
        slot = self.slot
        slot.ledger = lambda: {slot.key: {"at": 0}}
        slot.times = lambda: dict(receive=0, admit=1, effect=2)
        report = slot.finish()
        self.assertEqual(report["outcome"], "partial")
        self.assertIsNone(report["confirmedSeat"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["executor"]["marks"], [["receive", 0], ["admit", 1]])
        self.assertLessEqual(self.now, 331)
        slot.confirmed.assert_not_called()

    def gate(self):
        slot = self.slot
        slot.gate, slot.cancel, slot.held = Mock(), Mock(), Mock()
        slot.slot = {"blocker": "other"}
        slot.machine.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (slot.machine.root / "jobs").mkdir()
        (slot.machine.root / "jobs/calls.log").write_text('{"argv":["--bg","-n","other"]}\n')

        return slot

    def test_busy_gate_survives_preflight_and_quiet_window(self):
        slot = self.gate()

        def wait(_):
            self.now += 80
            return self.now > 400
        slot.cancel.wait.side_effect = wait
        slot.launches = lambda: int(self.now >= 240)
        slot.times = lambda: {"blocker": 239_234_567_890, "busy-admit": 239_500_000_000}
        slot.release()
        slot.held.set.assert_called_once()
        self.assertEqual(slot.hold_ms, 2000)
        self.assertEqual(slot.blocker_lead_ms, 765)

    def test_gate_rejects_out_of_order_admission(self):
        slot = self.gate()
        self.now = 1
        slot.cancel.wait.side_effect = [False, True]
        slot.times = lambda: {"blocker": 2, "busy-admit": 1}
        slot.release()
        slot.held.set.assert_not_called()
