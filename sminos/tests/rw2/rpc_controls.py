"""One private X2 RPC slot per actor. The launcher owns the carrier, not these clocks."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

import contract
import peer_guard
import runner
from observe import proof

WORKER = [sys.executable, "-IB", str(Path(__file__).with_name("rpc_worker.py"))]
KEYS = set("barrier caller source target project engine alias opId opCreated busyId".split())
OP = re.compile(r"peer-[a-f0-9]{32}")


def check(ok):
    if not ok:
        raise ValueError("invalid-rpc-slot")


def scene(barrier):
    row, ordinal = contract.trial(barrier)
    check(row["sender"] == "peer" and row["protocol"] == "peer-rpc" and row["hops"]["route"])
    return row["scene"]["id"].split("/")[1], ordinal


def plan_for(machine, barrier, caller):
    action, ordinal = scene(barrier)
    term = machine.terminals[caller]
    peer = machine.peer_target
    check(peer and not term.spawned and not term.closing.is_set() and term.ordinal == ordinal)
    runner.run([sys.executable, "-IB", str(Path(__file__).with_name("spawn.py")), "ready", caller,
                peer["machine"], peer["ref"], peer["cwd"], peer["project"]], env=machine.env, cwd=machine.cwd,
               stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=22)
    issued = proof.load(machine.root / ("issued-" + caller))
    check((issued is None) == (action == "spawn"))
    if issued:
        check(issued["barrier"] == (barrier if action in ("busy-stop", "stop") else None))
        result = issued["result"]
        check(issued["link"] == machine.connection and issued["caller"] == caller
              and result["cwd"] == peer["cwd"] and result["machine"] == peer["machine"]
              and result["project"]["id"] == peer["project"] and result["session"] == result["seat"])
        engine, alias = result["session"], result["alias"]
    else:
        engine, alias = None, "probe-" + uuid.uuid4().hex[:8]
    query = action == "busy-query"
    return dict(barrier=barrier, caller=caller, source=machine.identity["ref"], target=peer["ref"],
                project=peer["project"], engine=engine, alias=alias,
                opId=issued["opId"] if query else "peer-" + uuid.uuid4().hex,
                opCreated=issued["opCreated"] if query else
                datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                busyId="peer-" + uuid.uuid4().hex if action.startswith("busy-") else None)


def handle(machine, op, fields):
    check(machine.daemon and machine.daemon.poll() is None and machine.temp)
    if op in ("rpcPlan", "rpcArm"):
        check(not machine.rpc_slot)
        if op == "rpcPlan":
            plan = plan_for(machine, **fields)
        else:
            check(not machine.peer_target and set(fields) == {"plan"})
            plan = fields["plan"]
        slot = Slot(machine, plan)
        machine.rpc_slot = slot
        machine.used.add(plan["barrier"])
        return {"plan": plan} if op == "rpcPlan" else dict(barrier=plan["barrier"])
    slot = machine.rpc_slot
    check(slot and fields == {"barrier": slot.plan["barrier"]} and op not in slot.called)
    slot.verify()
    slot.called.add(op)
    if op == "rpcInvoke":
        return slot.invoke()
    if op == "rpcFinish":
        return slot.finish()
    check(slot.plan["busyId"])
    if op == "rpcBusy":
        check(slot.source and "rpcInvoke" not in slot.called)
        slot.proc = subprocess.Popen([*WORKER, "busy"], env=machine.env, cwd=machine.cwd,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        check(not slot.source and "rpcFinish" not in slot.called and slot.held.wait(25) and slot.gate.exists())
    return fields


class Slot:
    def __init__(self, machine, plan):
        check(set(plan) == KEYS and plan["barrier"] not in machine.used)
        action, ordinal = scene(plan["barrier"])
        self.machine, self.plan = machine, plan
        self.confirmed_seat = None
        self.source = bool(machine.peer_target)
        self.action = action
        self.called = set()
        self.pin = peer_guard.verify(machine.root)
        self.proc = self.timer = self.hold_ms = self.blocker_lead_ms = None
        self.held, self.cancel = threading.Event(), threading.Event()
        check(plan["source"] != plan["target"] and plan["source" if self.source else "target"] == machine.identity["ref"]
              and re.fullmatch("[a-zA-Z0-9_-]{16,64}", plan["source"])
              and str(uuid.UUID(plan["caller"])) == plan["caller"]
              and re.fullmatch("probe-[a-f0-9]{8}", plan["alias"]) and OP.fullmatch(plan["opId"])
              and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", plan["opCreated"]))
        busy = action.startswith("busy-")
        check((plan["busyId"] is not None) == busy)
        if busy:
            check(OP.fullmatch(plan["busyId"]) and plan["busyId"] != plan["opId"])
        peer = machine.peer_target
        self.slot = dict(plan, action=action, link=machine.connection, trace=uuid.uuid4().hex,
                         machine=peer["machine"] if peer else machine.identity["name"],
                         cwd=peer["cwd"] if peer else str(machine.cwd),
                         mode="retire" if action == "retire" else "halt",
                         blocker="other-" + plan["busyId"][-12:] if busy else None)
        if self.source:
            if action == "busy-query":
                issued = proof.load(machine.root / ("issued-" + plan["caller"]))
                self.slot["prior"] = dict(state="done", result=issued["result"])
        else:
            self.target(ordinal)
        self.trace = machine.root / self.slot["trace"]
        self.trace.touch()
        check(proof.write(machine.root / "rpc-arm", self.slot, once=True))
        if busy and not self.source:
            self.gate = machine.root / "jobs/barrier"
            self.gate.touch(exist_ok=False)
            self.timer = threading.Thread(target=self.release, daemon=True)
            self.timer.start()

    def verify(self):
        check(peer_guard.verify(self.machine.root) == self.pin
              and proof.load(self.machine.root / "rpc-arm") == self.slot)

    def ledger(self):
        return proof.load(self.machine.home / "daemon/rpcs.json", {})

    def target(self, ordinal):
        p, m = self.plan, self.machine
        check(m.project == p["project"])
        entries = self.ledger()
        scoped = "peer:" + p["source"] + ":"
        self.key = scoped + p["opId"]
        self.busy_key = scoped + p["busyId"] if p["busyId"] else None
        check(self.busy_key not in entries and (self.key in entries) == (self.action == "busy-query"))
        self.before = self.launches()
        if self.action == "spawn":
            check(p["engine"] is None and self.before == 0)
            return
        term = m.terminals[p["engine"]]
        check(term.spawned and term.ordinal == ordinal and not term.closing.is_set()
              and term.alias == p["alias"] and self.before == 1)
        (key, entry), = [(k, e) for k, e in entries.items() if k.startswith(scoped)
                         and e.get("rpc") == "peer.spawn" and e.get("outcome", {}).get("state") == "done"
                         and e["outcome"]["result"]["session"] == term.engine]
        origin = proof.load(m.root / ("from-" + proof.digest(key)))
        check(origin["caller"] == p["caller"] and origin["link"] == m.connection
              and self.spawn_matches(entry["outcome"]["result"], p["alias"]))
        check(origin["mode"] == ("auto" if self.action in ("stop", "busy-stop") else "default"))
        if self.action == "busy-query":
            check(key == self.key and p["opCreated"] == origin["created"])
            self.slot["prior"] = entry["outcome"]
        # Require the same live synthetic job before an irreversible stop.
        m.run([sys.executable, "-IB", str(Path(__file__).with_name("spawn.py")),
               "attach", term.engine, term.alias])
        if self.action != "busy-query":
            term.close()  # like stopProbe: never let the simulated mod outlive its job

    def spawn_matches(self, out, alias):
        return (out["machine"] == self.slot["machine"] and out["project"]["id"] == self.plan["project"]
                and out["cwd"] == self.slot["cwd"] and out["session"] == out["seat"]
                and out["alias"] == alias and not out.get("not_carried"))

    def launches(self):
        file = self.machine.root / "jobs/launches"
        return int(file.read_text() or "0") if file.exists() else 0

    def times(self):
        result = {}
        for line in self.trace.read_text().splitlines():
            at, name, _ = line.split()
            check(name not in result)
            result[name] = int(at)
        return result

    def release(self):
        # The unrelated job itself must have entered wake_engine's gate.
        # Neither a queued RPC nor a sender report starts the two-second hold.
        # Arming can precede a 180s quiet window plus actor preflight.
        # Still fail closed if the controller disappears before activation.
        deadline = time.monotonic() + 360
        try:
            while time.monotonic() < deadline and not self.cancel.wait(.005):
                if self.launches() != self.before + 1:
                    continue
                calls = (self.machine.root / "jobs/calls.log").read_text().splitlines()
                if not any(self.slot["blocker"] in json.loads(line)["argv"] for line in calls):
                    return
                times = self.times()
                start = time.monotonic_ns()
                if not ("blocker" in times and "busy-admit" in times
                        and times["blocker"] <= times["busy-admit"] <= start):
                    return
                self.blocker_lead_ms = (start - times["blocker"]) // 1_000_000
                self.held.set()
                time.sleep(2)
                self.gate.unlink()
                self.hold_ms = (time.monotonic_ns() - start) // 1000000
                return
        finally:
            self.gate.unlink(missing_ok=True)

    def close(self):
        if self.timer:
            self.cancel.set()
            self.timer.join(4)
            check(not self.timer.is_alive())
        if self.proc:
            try:
                if "rpcInvoke" in self.called:
                    out, _ = self.proc.communicate(timeout=15)
                    result = json.loads(out)
                    check(self.proc.returncode == 0 and result["outcome"] == "ok"
                          and result["barrier"] == self.plan["barrier"] and result["opId"] == self.plan["busyId"])
            finally:
                runner.stop(self.proc, group=True)
                self.proc.stdout.close()

    def invoke(self):
        check(self.source and bool(self.proc) == bool(self.plan["busyId"]))
        if self.proc:
            check(self.proc.poll() is None)
        m = self.machine
        result = runner.run([*WORKER, "invoke"], env=m.env, cwd=m.cwd, capture_output=True,
                            stdin=subprocess.DEVNULL, check=True, timeout=65)
        observed = json.loads(result.stdout)
        self.verify()
        barrier = observed["barrier"]
        check(barrier == self.plan["barrier"] and observed["opId"] == self.plan["opId"])
        row = contract.trial(barrier)[0]["scene"]
        end = observed["end"]
        ok = observed["outcome"] == "ok"
        result = observed["outcome"] if observed["outcome"] in ("refused", "failed") else "unknown"
        sender = dict(barrier=barrier, clock="peer", start="invoke", confirmation=None,
                      marks=[[row["marks"][0], end]] if ok else [], result=row["effect"] if ok else result,
                      bytes=row["bytes"] if ok else 0,
                      hops=dict(route=("real" if m.endpoint == "real" else "standin") if observed["contacted"]
                                else "failed", window="na"),
                      interventions=dict(retries=observed["retries"], stalls=int(end >= 1000), flaps=0,
                                         disruptions=0, retypes=0, clicks=0))
        return dict(sender=sender, end=end, outcome=observed["outcome"], violations=observed["violations"],
                    seat=observed["seat"])

    def confirmed(self, entries):
        entry = entries[self.key]
        outcome = entry["outcome"]
        check(entry["peer"] == self.plan["source"] and entry["opId"] == self.plan["opId"]
              and outcome["state"] == "done" and not entry.get("refused"))
        out = outcome["result"]
        engine = out["session"]
        if self.action in ("spawn", "busy-query"):
            check(entry["rpc"] == "peer.spawn" and self.spawn_matches(out, self.plan["alias"]))
            if self.action == "busy-query":
                check(outcome == self.slot["prior"])
        else:
            check(entry["rpc"] == "peer.stop" and entry["project"] == self.plan["project"]
                  and engine == out["thread"] == self.plan["engine"] and out["mode"] == self.slot["mode"]
                  and out["machine"] == self.slot["machine"] and out["alias"] == self.slot["alias"]
                  and not out["purged"])
        self.machine.run([*WORKER, "audit", engine])
        if self.action == "spawn":
            self.confirmed_seat = (engine, out["alias"])

    def foreground(self, deadline):
        # Rpcs.record observes the effect *before* committing the outcome.
        # Read the ledger first, then its trace, so a finished answer can't
        # race us into reporting an older prefix. Busy-query reads a prior
        # claim; it must never wait on or inherit that spawn's effect.
        preflight = min(deadline, time.monotonic() + 30)
        while True:
            entries = self.ledger()
            times = self.times()
            if self.action == "busy-query":
                return times, entries
            entry = entries.get(self.key)
            if entry and ("outcome" in entry or entry.get("tombstone")):
                return times, entries
            # Preflight can precede durable claim by the spawner check;
            # once admitted even a sender timeout cannot cancel host work.
            if entry is None and "receive" not in times:
                return times, entries
            pending = entry is not None or "admit" in times
            if time.monotonic() >= (deadline if pending else preflight):
                times.pop("effect", None)  # no durable confirmation by cutoff
                return times, entries
            time.sleep(.1)

    def finish(self):
        check(not self.source)
        # One audit budget, not extra time on the sender clock. The normal
        # launcher's own timeout is 300s; the slot may remain unresolved.
        deadline = time.monotonic() + 330
        if self.timer:
            check("rpcHeld" in self.called)
            self.timer.join(3)
            check(self.blocker_lead_ms is not None and self.hold_ms is not None and self.hold_ms >= 2000)
            # A future parallel relay may finish the urgent operation
            # before the unrelated spawn. This is audit time only.
            until = time.monotonic() + 15
            while "outcome" not in self.ledger().get(self.busy_key, {}):
                check(time.monotonic() < until)
                time.sleep(.025)
        times, entries = self.foreground(deadline)
        check("invalid" not in times)
        if self.busy_key:
            busy = entries[self.busy_key]["outcome"]
            check("busy-effect" in times and busy["state"] == "done"
                  and self.spawn_matches(busy["result"], self.slot["blocker"])
                  and busy["result"]["session"] != self.plan["engine"])
        row = contract.trial(self.plan["barrier"])[0]
        marks = []
        violations = []
        for name in row["host"]:
            if name not in times:
                break
            if name == row["host"][-1]:
                try:
                    self.confirmed(entries)
                except (KeyError, ValueError, OSError, subprocess.SubprocessError):
                    violations.append("false-state")
                    break
            marks.append([name, (times[name] - times["receive"] + 999999)//1000000])
        if self.launches() > self.before + int(self.action == "spawn" or bool(self.busy_key)):
            violations.append("duplicate")
        self.verify()
        ok = len(marks) == len(row["host"]) and not violations
        hops = dict(endpoint=self.machine.endpoint if marks else "failed", uplink="real" if marks else "failed",
                    daemon="real" if marks else "failed", bridge="na", inbox="na")
        executor = dict(barrier=self.plan["barrier"], owner="peer", clock="host", marks=marks, hops=hops,
                        result=row["scene"]["effect"] if ok else "unknown",
                        reads=int("snapshot" in times), repeated=0)
        if not ok:
            self.confirmed_seat = None
        seat = self.confirmed_seat
        return dict(executor=executor, holdMs=self.hold_ms, blockerLeadMs=self.blocker_lead_ms,
                    violations=violations,
                    confirmedSeat=dict(engine=seat[0], alias=seat[1]) if seat else None,
                    outcome="ok" if ok else "partial" if marks else "failed")
