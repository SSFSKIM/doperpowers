"""Join only observations for one pre-armed host attempt. No sender claims."""
import hashlib
import json
import time
import uuid

import contract
from observe import proof

VIEWS = ("upgrade", "rollback", "child", "open", "launch", "reopen", "cold-small", "cold-long", "switch", "reattach", "short-drop", "long-drop")
ACTIONS = {**dict.fromkeys(VIEWS, "subscribe"), "older": "rows", "search": "rows", "wake-attention": "request",
           "revoked": "audit", "old-peer": "audit", "cut-before": "audit", "notice": "request", "settle": "decide",
           "send": "send", "resume-send": "send", "lost-reply": "send", "steer": "steer", "stop": "interrupt", "answer": "decide"}
STAGES = ("receive", "socketRead", "dispatch", "bridgeConnect", "firstSnapshot", "queued",
          "read", "build", "snapshot", "emit", "admit", "effect")


class Attempt:
    def __init__(self, machine, terminal, barrier, hold, op_id=None, sub=None):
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
        self.machine = machine
        self.action = action
        self.continuity = scene in ("launch", "reopen", "switch", "reattach", "short-drop", "long-drop",
                                    "upgrade", "rollback")
        self.disk = not self.remote and scene in ("child", "older", "search")
        self.path = machine.root / uuid.uuid4().hex
        self.arm = machine.root / ("arm-" + terminal.engine)
        self.lock = self.path.with_suffix(".hold")
        self.path.touch()
        self.offset = terminal.path.stat().st_size
        # A retained upstream may still see the update after the page went
        # away. Only these scenes can legitimately use an existing page.
        # A switch does only while its reader stayed open (Producer.held): `sub` names it.
        self.attached = scene == "switch" and sub is not None
        reuse = (self.disk or action == "rows" or scene in ("upgrade", "rollback") or self.attached
                 or scene == "short-drop" and self.remote)
        self.selection = dict(engine=terminal.engine, action=action, trace=self.path.name, hold=hold,
                              op=op_id, sub=sub, marker=terminal.marker, launch=terminal.launch,
                              request=terminal.request_id, disk=self.disk, continuity=self.continuity,
                              next=contract.record(ordinal, terminal.count), delay=machine.delays.pop(terminal.engine, {}),
                              attached=self.attached,
                              **(machine.reader(terminal.engine, sub) if reuse else {}))
        if self.remote and scene in ("older", "long-drop"):
            self.selection["older"] = terminal.older
        if scene == "child":
            self.selection["agent"] = terminal.child_id
        if action == "audit":
            self.before = self.history()
        elif action == "request" and terminal.request_id:
            proof.reserve(machine.root, self.selection, "request", terminal.request_id)
        if hold == "snapshot":
            self.lock.touch()
        terminal.arm("reply" if hold == "reply" else None)
        tmp = self.arm.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.selection))
        tmp.replace(self.arm)
        self.released = False

    def local(self, event, facts):
        if event in ("position", "request"):
            value = facts.get("uuid") or facts["id"]
            if proof.reserve(self.machine.root, self.selection, event, value) and event == "request":
                self.selection["request"] = value
                proof.write(self.arm, self.selection)
            return
        if event == "answered":
            if self.action != "decide" or getattr(self.terminal.context, "request", None) != self.selection["request"]:
                return
            proof.reserve(self.machine.root, self.selection, "consumed", self.terminal.context.answer)
        if event in ("admitted", "entered", "held", "interrupted") and self.action != "audit":
            cmd = getattr(self.terminal.context, "command", None) or {}
            selected = proof.load(self.path.with_suffix(".command"))
            if (not selected or selected != cmd.get("id")
                    or event == "entered" and facts["action"] != self.action):
                self.local("ambiguous", {})
                if event == "entered":
                    self.local("unexpected", facts)
                return
        proof.mark(self.machine.root, self.selection, event, int(facts.get("normalized", False)))

    def release(self):
        self.lock.unlink(missing_ok=True)
        try:
            self.terminal.release()
            self.released = True
        except Exception:
            self.local("error", {})

    def abandon(self):
        self.lock.unlink(missing_ok=True)
        self.arm.unlink(missing_ok=True)
        self.terminal.release(abandon=True)

    def events(self):
        out = []
        current = self.machine.connection
        # Cross-generation effects are valid only for the selected operation.
        bound = proof.load(self.path.with_suffix(".op"))
        # An accepted RPC and the mod's independent consumption can be seen
        # in either order. The winning worker must be the selected one.
        lines = self.path.read_text().splitlines()
        accepted = proof.load(self.path.with_suffix(".accepted"))
        consumed = proof.load(self.path.with_suffix(".consumed"))
        fresh = current and self.path.with_suffix(".selected-" + current).exists()
        for line in lines:
            t, name, n, *source = line.split()
            if name == "answered" and (not accepted or accepted != consumed):
                if not accepted and self.arm.exists() and proof.busy(self.machine.root, self.terminal.engine):
                    continue
                name = "ambiguous"
            if not source or source[0] == current or bound:
                if name == "retained":
                    # A reconnect can open a new subscription after the
                    # retained one observed the row. Prefer the fresh trace,
                    # never mix one reader's update with the other's open.
                    if not fresh:
                        out.extend((int(t), event, 0) for event in ("snapshot", "emit"))
                        if int(n):
                            out.append((int(t), "provider", 0))
                else:
                    out.append((int(t), name, int(n)))
        return sorted(out)

    def reader(self):
        if self.disk:
            key = self.selection.get("reader")
            if key and self.machine.reader(self.terminal.engine).get("reader") == key:
                return key
            return None
        key = proof.load(self.path.with_suffix(".reader-" + (self.machine.connection or "local")))
        if not key and self.continuity and any(name == "snapshot" for _, name, _ in self.events()):
            return self.selection.get("reader")
        return key

    def fault(self, names):
        if "error" in names or self.terminal.cancelled and not hasattr(self.terminal, "stopped_at"):
            return "witness"
        if "ambiguous" in names or self.selection.get("ambiguous") and (
                self.continuity or self.action == "rows" or self.disk):
            return "ambiguous"
        if self.remote and proof.connection(self.machine.root) != self.machine.connection:
            return "generation"
        if self.attached and "reader" not in proof.reader(self.machine.root, self.terminal.engine,
                                                          self.machine.connection, self.selection["sub"]):
            return "ambiguous"  # closed since: what followed belongs to no one reader
        return None

    def status(self):
        events = self.events()
        names = [name for _, name, _ in events]
        return dict(barrier=self.barrier, held="held" in names and not self.released, fault=self.fault(names),
                    entered=names.count("entered") + names.count("unexpected"), snapshots=names.count("snapshot"),
                    normalized=sum(n for _, name, n in events if name in ("entered", "unexpected")))

    def final(self):
        # Read back the append-only target after the last status poll.
        # Never count record zero from the original history.
        marker, prefix = self.terminal.marker, "[sminos steer from human]\n"
        entered = normalized = 0
        fault = self.status()["fault"]
        try:
            with self.terminal.path.open("rb") as rows:
                if rows.seek(0, 2) < self.offset:
                    raise ValueError("history-replaced")
                rows.seek(self.offset)
                for line in rows:
                    row = json.loads(line)
                    if row.get("type") != "user" or row.get("sessionId") != self.terminal.engine:
                        continue
                    content = row["message"]["content"]
                    if isinstance(content, list):
                        if len(content) != 1 or not content[0].get("text", "").startswith(prefix):
                            continue
                        content = content[0]["text"][len(prefix):]
                    if content in (marker, marker[:-1]):
                        entered += 1
                        normalized += int(content != marker)
        except (OSError, ValueError, KeyError):
            fault = "witness"
        if self.status()["held"] and fault is None:
            fault = "witness"
        if entered > 1:
            fault = "ambiguous"
        return dict(entered=entered, normalized=normalized, fault=fault)

    def history(self):
        # Compare the entire synthetic transcript, not the presence of a
        # marker (it already occurs at the start of the original history).
        if proof.busy(self.machine.root, self.terminal.engine):
            return None
        digest = hashlib.sha256(self.terminal.path.read_bytes()).digest()
        ledger = self.machine.home / "daemon/rpcs.json"
        entries = json.loads(ledger.read_bytes()) if ledger.exists() else {}
        relevant = {op: e for op, e in entries.items() if op != "ledger" and e.get("session") == self.terminal.engine}
        if any("outcome" not in e for e in relevant.values()):
            return None
        return digest, set(relevant)

    def audit(self):
        # The route and sender audit belongs to RW1. Even a claim whose
        # outcome did not arrive is outstanding work at the host.
        start = time.monotonic_ns()
        after = self.history()
        events = self.events()
        clean = (after and after == self.before and not proof.busy(self.machine.root, self.terminal.engine) and self.terminal.proc.poll() is None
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
        if self.fault(names) or "held" in names and not self.released:
            result = "failed"
        hops = dict.fromkeys(("endpoint", "daemon", "uplink", "inbox"), "na")
        hops["bridge"] = "real" if set(names).intersection(
            ("firstSnapshot", "admitted", "raised", "answered", "interrupted", "update", "bridged")) else "skipped"
        if self.disk and self.reader():
            hops["bridge"] = "real"
        if self.remote:
            hops.update(endpoint=self.endpoint, daemon="real" if "provider" in names else "skipped",
                        uplink="real" if "dispatch" in marks or "snapshot" in marks else "skipped")
        ranges = [n for _, event, n in events if event == "range"]
        reads = len(ranges)
        repeated = len(ranges) - len(set(ranges))
        start = marks.get("receive", 0)
        times = [[k, (t - start + 999999) // 1000000] for k, t in marks.items()]
        answer = dict(barrier=self.barrier, clock="host", owner=self.row["scene"]["owner"], marks=times, result=result,
                      reads=reads, repeated=repeated, hops=hops)
        if not self.remote:
            answer["wireBytes"] = sum(n for _, event, n in events if event == "wire")
        return answer
