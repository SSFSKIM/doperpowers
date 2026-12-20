"""Join only observations for one pre-armed host attempt. No sender claims."""
import hashlib
import json
import time
import uuid

import contract

VIEWS = ("upgrade", "rollback", "child", "open", "launch", "reopen", "cold-small", "cold-long", "switch", "reattach", "short-drop", "long-drop")
ACTIONS = {**dict.fromkeys(VIEWS, "subscribe"), "older": "rows", "search": "rows", "wake-attention": "request",
           "revoked": "audit", "old-peer": "audit", "cut-before": "audit", "notice": "request", "settle": "decide",
           "send": "send", "resume-send": "send", "lost-reply": "send", "steer": "steer", "stop": "interrupt", "answer": "decide"}
STAGES = ("receive", "socketRead", "dispatch", "bridgeConnect", "firstSnapshot", "queued",
          "read", "build", "snapshot", "emit", "admit", "effect")


class Attempt:
    def __init__(self, machine, terminal, barrier, hold):
        row, ordinal = contract.trial(barrier)
        owner, name = row["scene"]["id"].split("/")
        scene = name.removesuffix("-bulk")
        action = ACTIONS[scene]
        if (owner not in ("A", "peer") or (owner == "peer" or scene == "resume-send") != terminal.spawned
                or (scene == "resume-send") != hasattr(terminal, "stopped_at")
                or row["hops"]["route"] != machine.remote or ordinal != terminal.ordinal
                or (scene.startswith("cold-") and scene[5:] != terminal.size)
                or (scene == "child" and not terminal.child_id)
                or hold not in (None, "snapshot", "reply")
                or (hold == "snapshot" and action != "subscribe")
                or (hold == "reply" and action not in ("send", "steer"))):
            raise ValueError("wrong-target")
        self.barrier, self.row, self.terminal = barrier, row, terminal
        self.endpoint, self.remote = machine.endpoint, machine.remote
        self.path = machine.root / uuid.uuid4().hex
        self.arm = machine.root / ("arm-" + terminal.engine)
        self.lock = self.path.with_suffix(".hold")
        self.path.touch()
        self.selection = dict(engine=terminal.engine, action=action, trace=self.path.name, hold=hold,
                              next=contract.record(ordinal, terminal.count), delay=machine.delays.pop(terminal.engine, {}))
        if scene == "child":
            self.selection["agent"] = terminal.child_id
        if action == "audit":
            self.machine = machine
            self.before = self.history()
        if hold == "snapshot":
            self.lock.touch()
        terminal.arm("reply" if hold == "reply" else None)
        tmp = self.arm.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.selection))
        tmp.replace(self.arm)
        self.released = False

    def local(self, event, facts):
        with self.path.open("a") as f:
            if event == "entered" and facts["action"] != self.selection["action"]:
                print(time.monotonic_ns(), "mismatch", 0, file=f)
            print(time.monotonic_ns(), event, int(facts.get("normalized", False)), file=f)

    def release(self):
        self.lock.unlink(missing_ok=True)
        self.terminal.release()
        self.released = True

    def events(self):
        return sorted((int(t), name, int(n)) for t, name, n in
                      (line.split() for line in self.path.read_text().splitlines()))

    def status(self):
        events = self.events()
        names = [name for _, name, _ in events]
        if "error" in names:
            raise ValueError("failed-witness")
        return dict(barrier=self.barrier, held="held" in names and not self.released,
                    entered=names.count("entered"), snapshots=names.count("snapshot"),
                    normalized=sum(n for _, name, n in events if name == "entered"))

    def history(self):
        # Compare the entire synthetic transcript, not the presence of a
        # marker (it already occurs at the start of the original history).
        digest = hashlib.sha256(self.terminal.path.read_bytes()).digest()
        ledger = self.machine.home / "daemon/rpcs.json"
        entries = json.loads(ledger.read_bytes()) if ledger.exists() else {}
        relevant = {op: e for op, e in entries.items() if e.get("session") == self.terminal.engine}
        if any("outcome" not in e for e in relevant.values()):
            return None
        return digest, set(relevant)

    def audit(self):
        # The route and sender audit belongs to RW1. Even a claim whose
        # outcome did not arrive is outstanding work at the host.
        start = time.monotonic_ns()
        after = self.history()
        self.arm.unlink()
        events = self.events()
        clean = (after and after == self.before and self.terminal.proc.poll() is None
                 and not self.terminal.held and not any(event in ("receive", "admitted", "entered", "error", "inflight")
                                                        for _, event, _ in events))
        marks = [["audit", 0]]
        if clean:
            marks.append(["verified", (time.monotonic_ns() - start + 999999) // 1000000])
        hops = dict.fromkeys(("daemon", "uplink", "endpoint", "bridge", "inbox"), "na")
        if self.row["hops"]["daemon"]:
            service = self.machine.home / "daemon"
            status = service / "uplink-status.json"
            up = (self.machine.daemon.poll() is None and (service / "feed.sock").is_socket()
                  and status.exists() and json.loads(status.read_bytes()).get("mode") == "provider")
            hops.update(endpoint=self.endpoint, daemon="real" if up else "failed",
                        uplink="real" if up and self.machine.rl10.exists() else "failed")
        evidence = dict(clock="host", owner="A", barrier=self.barrier, reads=0, repeated=0,
                        marks=marks, result=self.row["scene"]["effect"] if clean else "unknown", hops=hops)
        if not self.remote:
            evidence["wireBytes"] = sum(n for _, event, n in events if event == "wire")
        return evidence

    def finish(self):
        if self.selection["action"] == "audit":
            return self.audit()
        self.arm.unlink()
        events = self.events()
        names = [name for _, name, _ in events]
        marks = {}
        result = "unknown"
        effect = self.row["scene"]["effect"]
        for stamp, event, _ in events:
            if event == "admitted" and not self.remote:
                event = "admit"
            if event in ("entered", "interrupted", "answered") and "admit" in marks:
                if event == {"settled": "answered", "interrupted": "interrupted"}.get(effect, "entered"):
                    event = "effect"
                    result = effect
            if event == "snapshot" and "receive" in marks:
                result = effect
            if event in STAGES and (event == "receive" or "receive" in marks):
                marks.setdefault(event, stamp)
        if "error" in names or "mismatch" in names or "held" in names and not self.released:
            result = "failed"
        hops = dict.fromkeys(("endpoint", "daemon", "uplink", "inbox"), "na")
        hops["bridge"] = "real" if set(names).intersection(
            ("firstSnapshot", "admitted", "raised", "answered", "interrupted", "update", "bridged")) else "skipped"
        if self.remote:
            hops.update(endpoint=self.endpoint, daemon="real" if "provider" in names else "skipped",
                        uplink="real" if "dispatch" in marks or "snapshot" in marks else "skipped")
        ranges = [n for _, event, n in events if event == "range"]
        reads = names.count("read") + len(ranges)
        repeated = max(0, names.count("read") - 1) + len(ranges) - len(set(ranges))
        start = marks.get("receive", 0)
        times = [[k, (t - start + 999999) // 1000000] for k, t in marks.items()]
        answer = dict(barrier=self.barrier, clock="host", owner=self.row["scene"]["owner"], marks=times, result=result,
                      reads=reads, repeated=repeated, hops=hops)
        if not self.remote:
            answer["wireBytes"] = sum(n for _, event, n in events if event == "wire")
        return answer
