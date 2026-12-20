"""Join only observations for one pre-armed host attempt. No sender claims."""
import json
import time
import uuid

import contract

VIEWS = ("open", "launch", "reopen", "cold-small", "cold-long", "switch", "reattach", "short-drop", "long-drop")
ACTIONS = {**dict.fromkeys(VIEWS, "subscribe"), "notice": "request", "settle": "decide",
           "send": "send", "lost-reply": "send", "steer": "steer", "stop": "interrupt", "answer": "decide"}
STAGES = ("receive", "socketRead", "dispatch", "bridgeConnect", "firstSnapshot", "queued",
          "read", "build", "snapshot", "emit", "admit", "effect")


class Attempt:
    def __init__(self, machine, terminal, barrier, hold):
        row, ordinal = contract.trial(barrier)
        owner, name = row["scene"]["id"].split("/")
        scene = name.removesuffix("-bulk")
        action = ACTIONS[scene]
        if (owner not in ("A", "peer") or (owner == "peer") != terminal.spawned
                or row["hops"]["uplink"] != machine.remote or ordinal != terminal.ordinal
                or (scene.startswith("cold-") and scene[5:] != terminal.size)
                or hold not in (None, "snapshot", "reply")
                or (hold == "snapshot" and action != "subscribe")
                or (hold == "reply" and action not in ("send", "steer"))):
            raise ValueError("wrong-target")
        self.barrier, self.row, self.terminal = barrier, row, terminal
        self.endpoint, self.remote = machine.endpoint, machine.remote
        self.path = machine.root / uuid.uuid4().hex
        self.arm = machine.root / "arm"
        self.lock = self.path.with_suffix(".hold")
        self.path.touch()
        self.selection = dict(engine=terminal.engine, action=action, trace=self.path.name, hold=hold,
                              next=contract.record(ordinal, terminal.count))
        if hold == "snapshot":
            self.lock.touch()
        terminal.arm("reply" if hold == "reply" else None)
        tmp = self.arm.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.selection))
        tmp.replace(self.arm)
        self.released = False

    def local(self, event, facts):
        with self.path.open("a") as f:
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

    def finish(self):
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
        if "error" in names or "held" in names and not self.released:
            result = "failed"
        hops = dict.fromkeys(("endpoint", "daemon", "uplink", "inbox"), "na")
        hops["bridge"] = "real" if set(names).intersection(
            ("firstSnapshot", "admitted", "raised", "answered", "interrupted", "update")) else "skipped"
        if self.remote:
            hops.update(endpoint=self.endpoint, daemon="real" if "provider" in names else "skipped",
                        uplink="real" if "dispatch" in marks or "snapshot" in marks else "skipped")
        reads = names.count("read")
        start = marks.get("receive", 0)
        times = [[k, (t - start + 999999) // 1000000] for k, t in marks.items()]
        answer = dict(barrier=self.barrier, clock="host", owner=self.row["scene"]["owner"], marks=times, result=result,
                      reads=reads, repeated=max(0, reads - 1), hops=hops)
        if not self.remote:
            answer["wireBytes"] = sum(n for _, event, n in events if event == "wire")
        return answer
