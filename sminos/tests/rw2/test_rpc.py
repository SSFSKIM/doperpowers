"""Two supervised producers. Only the endpoints, relay and engines are stand-ins."""
import json
import threading
import unittest
import uuid

import peer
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
        self.drop = False
        self.serve = self.source.ep.serve
        self.source.ep.serve = self.door
        b = self.target.ask("start", **self.target.args)
        self.dest = dict(machine="mac-b", ref=peer.TARGET, cwd=b["cwd"], project=b["project"])
        self.source.args["peerTarget"] = dict(self.dest, org="org-1")
        a = self.source.ask("start", **self.source.args)
        directory = peer.org(marker=b["cwd"])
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
            conn.write(dict(t="peer-welcome", ref=peer.CALLER, name="mac-a"))
            req = json.loads(conn.read_line(10))
            dest = self.target.ep
            op = req["opId"]
            fields = dict(opId=op, opCreated=req["opCreated"], peer=peer.CALLER)
            with self.slot:
                if req["t"] == "peer-query":
                    dest.send(dict(t="query", **fields))
                    answer = dest.wait(lambda r: r["t"] == "queried" and r["opId"] == op, timeout=15)
                else:
                    nonce = uuid.uuid4().hex
                    dest.send(dict(t="rpc", rpc=dict(**fields, nonce=nonce, machine="mac-b", created=ep.iso(),
                                                    rpc=req["rpc"], args=req["args"], project=req.get("project", ""))))
                    answer = dest.wait(lambda r: r["t"] == "rpc-result" and r["nonce"] == nonce, timeout=20)
            if not self.drop:
                conn.write(dict(answer, t="peer-result", id=req["id"], targetRef=peer.TARGET,
                                state=answer.get("state", "done")))
        finally:
            conn.close()

    def run_slot(self, scene):
        barrier = uuid.uuid4().hex + ":peer/" + scene + ":macos/relay/quick#0"
        if scene != "spawn":
            halt = {"barrier": barrier} if scene in ("stop", "busy-stop") else {}
            child = self.source.ask("spawnOn", caller=self.caller, **self.dest, **halt)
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
        self.assertEqual(report["outcome"], "ok", report)
        self.assertEqual(report["executor"]["barrier"], barrier)
        self.assertEqual(report["executor"]["hops"]["endpoint"], "standin")
        self.assertNotIn("wireBytes", report["executor"])
        self.assertNotIn(self.caller, json.dumps(report))
        self.assertEqual(result["sender"]["barrier"], barrier)
        self.assertEqual(result["sender"]["hops"]["route"], "standin")
        if scene.startswith("busy-"):
            self.assertGreaterEqual(report["holdMs"], 2000)
        if self.drop:
            self.assertNotEqual(result["outcome"], "ok")
            self.assertEqual(result["sender"]["marks"], [])
            return
        self.assertEqual(result["outcome"], "ok", result)
        row, _ = peer.trial(barrier)
        self.assertEqual([m[0] for m in result["sender"]["marks"]], row["scene"]["marks"])
        self.assertEqual([m[0] for m in report["executor"]["marks"]], row["host"])
        for side in result["sender"], report["executor"]:
            self.assertEqual(side["result"], row["scene"]["effect"])
        if scene == "spawn":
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
        failure = self.source.ask("spawnOn", caller=self.caller, **self.dest,
                                  barrier=uuid.uuid4().hex + ":peer/stop:macos/relay/quick#0", fails=True)
        self.assertEqual(failure["error"], "halt-ineligible")
        self.assertFalse(self.target.ep.frames("rpc-result"))

    def test_entry_without_receipt(self):
        self.drop = True
        self.run_slot("spawn")
