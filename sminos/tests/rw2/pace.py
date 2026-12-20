"""X1 stream. Host-local launch and output witnesses, not a remote clock estimate."""
import bisect
import json
import threading
import time
import uuid

import contract

N = 5360
PERIOD = 10_000_000  # ns


class Stream:
    def __init__(self, machine, terminal, barriers):
        self.markers = contract.catalog()["streamMarkers"]
        if len(barriers) != len(self.markers) or terminal.turn or terminal.spawned:
            raise ValueError("bad-stream")
        for j, barrier in enumerate(barriers):
            row, i = contract.trial(barrier)
            if (row["scene"]["id"] != "A/stream" or row["hops"]["uplink"] != machine.remote
                    or barrier.split("#")[0] != barriers[0].split("#")[0]
                    or i != terminal.ordinal * len(self.markers) + j):
                raise ValueError("bad-train")
        self.barriers, self.terminal = barriers, terminal
        self.remote, self.endpoint = machine.remote, machine.endpoint
        self.path = machine.root / uuid.uuid4().hex
        self.path.touch()
        self.arm = machine.root / ("arm-" + terminal.engine)
        self.count = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.start = None
        selected = machine.reader(terminal.engine)
        self.reader = selected.get("reader")
        temp = self.arm.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(action="stream", engine=terminal.engine, trace=self.path.name,
                                        markers=self.markers, ordinal=terminal.ordinal,
                                        **selected)))
        temp.replace(self.arm)

    def emit(self):
        self.start = time.monotonic_ns()
        try:
            self.thread.start()
        except BaseException:
            self.start = None
            raise

    def run(self):
        try:
            for i in range(N):
                remaining = self.start + i * PERIOD - time.monotonic_ns()
                if self.stop.wait(max(0, remaining) / 1e9):
                    return
                if i in self.markers:
                    with self.path.open("a") as f:
                        print(time.monotonic_ns(), "receive", i, file=f)
                if i == 0:
                    self.terminal.arm("stream")
                else:
                    self.terminal.chunk(i)
                self.count += 1
            self.terminal.end_stream()
        except Exception:
            # Preserve the observed prefix, never retry a marker.
            self.stop.set()

    def close(self):
        self.stop.set()
        try:
            if self.thread.is_alive():
                self.terminal.cancel()
        finally:
            if self.thread.ident is not None:
                self.thread.join()
            self.arm.unlink(missing_ok=True)

    def collect(self):
        verified = False
        if self.count == N and not self.stop.is_set():
            with self.terminal.path.open() as f:
                last = json.loads(f.readlines()[-1])
            text = "".join(f"{self.terminal.ordinal:08d}{i:08d}" for i in range(N))
            verified = last.get("message", {}).get("content") == [{"type": "text", "text": text}]
        marks = {i: {} for i in self.markers}
        wire = [0] * len(marks)
        for line in self.path.read_text().splitlines():
            stamp, kind, n = line.split()
            at, value = int(stamp), int(n)
            if kind == "wire":
                # Each byte belongs to the following marker. The last marker
                # includes the remaining suffix and the completed row.
                index = bisect.bisect_left(self.markers, (at - self.start) / PERIOD)
                wire[min(index, len(wire) - 1)] += value
            elif value in marks:
                marks[value].setdefault(kind, at)

        executors, lags = [], []
        for k, (i, events) in enumerate(marks.items()):
            timeline = []
            receive = events.get("receive")
            if receive is not None:
                timeline.append(["receive", 0])
                if events.get("snapshot", -1) >= receive:
                    timeline.append(["snapshot", (events["snapshot"] - receive + 999999) // 1000000])
            lags.append(None if receive is None else (receive - self.start - i * PERIOD + 999999) // 1000000)
            observed = len(timeline) == 2
            hops = dict(endpoint=self.endpoint, daemon="na", bridge="real" if observed else "skipped",
                        inbox="na", uplink="na")
            if self.remote:
                hops.update(daemon="real" if "provider" in events else "skipped",
                            uplink="real" if observed else "skipped")
            witness = dict(barrier=self.barriers[k], clock="host", owner="A", marks=timeline,
                           result="observed" if verified and observed else "unknown", reads=0, repeated=0, hops=hops)
            if not self.remote:
                witness["wireBytes"] = wire[k]
            executors.append(witness)
        return dict(executors=executors, count=self.count, verified=verified, lagMs=lags,
                    reader=self.reader if any("snapshot" in m for m in marks.values()) else None)
