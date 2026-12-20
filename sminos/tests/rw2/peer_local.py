"""One local X1 peer control. Private pipe, disposable scratch daemon, no hub.

The local lifecycle authorities are synchronous (not loopback RPC). For say,
let the unmodified CLI use daemon run's executor and observe its real push.
The job is scripted; the transcript, socket, delivery ledger and reply are not.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time

import contract
import peer
import runner

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "skills/sminos/scripts"


def require(value):
    if not value:
        raise ValueError("missing witness")


def daemon(barrier):
    """Observe the matching daemon delivery pass, not the CLI's round trip."""
    import sminos as s
    state = Path(os.environ["WAKE_ENGINE_STATE"])
    deliver, push = s.deliver_next, s.holder_push
    worker = threading.local()

    def received(*args, **kwargs):
        worker.origin = time.monotonic_ns()
        try:
            return deliver(*args, **kwargs)
        finally:
            worker.origin = None

    def admitted(project, member, session, e, *args, **kwargs):
        origin = getattr(worker, "origin", None)
        if origin is None:
            return push(project, member, session, e, *args, **kwargs)
        admit = peer.elapsed(origin)
        status = push(project, member, session, e, *args, **kwargs)
        stamp = dict(barrier=barrier, project=project.id, session=session, event=s.event_hash(e),
                     origin=origin, admit=admit, submitted=peer.elapsed(origin), status=status)
        # A failed observer loses the witness; do not fail a real push.
        with contextlib.suppress(OSError), (state / "pushes").open("ab") as out:
            out.write(peer.line(stamp))
        return status

    s.deliver_next, s.holder_push = received, admitted
    s.main(["daemon", "run"])


class Local:
    def __init__(self, barrier, stack):
        row, ordinal = contract.trial(barrier)
        require(row["sender"] == "peer" and row["path"] == "local")
        self.row, self.barrier = row, barrier
        self.scene = row["scene"]["id"].split("/")[1]
        self.stack = stack
        self.rig = peer.Rig(row, barrier, ordinal)
        self.sender, self.host = [], []
        self.daemon = None
        self.origin = self.start = None
        self.reads = self.wire = 0
        self.inbox = False
        self.violations = []

    def setup(self):
        root = self.stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp", prefix="rwpl-"))
        self.profile = p = peer.Profile(Path(root).resolve(), "mac-a", self.barrier, False)
        p.env.pop("SMINOS_THIN")
        p.env.update(WAKE_ENGINE_MAX_LIFE="600", SMINOS_DERIVE_EVERY="0", GIT_ALLOW_PROTOCOL="file")
        self.stack.callback(p.call, "cleanup")
        self.rig.target = self.rig.sender = p
        self.state = p.engine
        # This interpreter serves just this one profile. Bind even the read
        # side before importing sminos; never inherit plugin/agent settings.
        os.environ.clear()
        os.environ.update(p.env)
        self.stack.enter_context(contextlib.chdir(p.repo))
        sys.path[:0] = [str(HERE.parent), str(SCRIPTS)]
        import sminos
        self.s = sminos
        self.project = sminos.resolve_project(os.getcwd(), fresh=True)
        require(self.project.id == "proj-alpha")
        self.caller = self.rig.caller = p.call("spawn", remote=False, alias="caller", task="caller")["sid"]
        os.environ["CLAUDE_CODE_SESSION_ID"] = self.caller
        self.sid = None
        self.stopped = self.scene in ("held", "wake")
        if self.scene != "discover":
            self.launch()
            if self.scene != "spawn":
                self.sid = self.rig.sid = self.rig.invoke("spawn", alias="child", task=self.rig.marker)["sid"]
                if self.stopped:
                    self.rig.invoke("stop", mode="halt", sid=self.sid)
        if self.scene == "held":
            (self.state / "fail-job").touch()
        self.pids = self.check_ready()
        self.before = set(self.state.glob("spec-*.json"))

    def launch(self):
        p = self.profile
        code = (f"import sys; sys.path[:0]={[str(HERE), str(SCRIPTS)]!r}; "
                "import peer_local; peer_local.daemon(sys.stdin.readline().strip())")
        self.daemon = subprocess.Popen([sys.executable, "-B", "-c", code], cwd=p.repo, env=p.env,
                                       start_new_session=True, stdin=subprocess.PIPE,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.stack.callback(runner.stop, self.daemon, timeout=10, group=True)
        with self.daemon.stdin as control:
            control.write((self.barrier + "\n").encode())
        until = time.monotonic() + 30
        while not self.running():
            require(self.daemon.poll() is None and time.monotonic() < until)
            time.sleep(.01)

    def running(self):
        if self.daemon is None or self.daemon.poll() is not None:
            return False
        lock = self.profile.run_lock
        try:
            # Don't probe the lock until this daemon has acquired it. A
            # shared flock before its own nonblocking exclusive can win.
            if not lock.read_text().startswith(f"pid {self.daemon.pid} "):
                return False
            # Discovery prices the ListEnv transition, not later services.
            # All other rows need this loop's initial projection and serving
            # sockets, not merely the pid the daemon writes before startup.
            if self.scene != "discover":
                status = json.loads((lock.parent / "waiter.json").read_bytes())
                if status.get("pid") != self.daemon.pid or (status.get("loop") or {}).get("startMs") is None:
                    return False
                if not all((lock.parent / name).is_socket() for name in ("query.sock", "cli.sock")):
                    return False
        except (OSError, ValueError):
            return False
        return self.s.sibling_module("sminos_agent_threads").daemon_runs()

    def seat(self, sid, alias, stopped=False):
        s = self.s
        seat = s.reload_seat(sid)
        member = s.member_row(self.project, sid)
        require(seat and seat["current"] == sid and seat["alias"] == alias
                and member and member.local and member.alias == alias and member.session == sid
                and seat["cwd"] == os.getcwd() and s.seat_project_strictly(seat).id == self.project.id
                and s.process_holds(sid) == (not stopped, True)
                and bool(s.live_now(sid)) != stopped)
        return seat

    def directory(self):
        info, rows, notes = self.s.sibling_module("sminos_agent_threads").hosts_view(self.caller)
        local, = rows
        require(info["project_id"] == self.project.id and info["cwd"] == os.getcwd()
                and not info["enrolled"] and local["local"] and local["machine"] == info["machine"]
                and len(peer.line([info, rows, notes])) >= 256)
        return local["start"]

    def check_ready(self):
        self.s.forget_caches()
        require(self.s.resolve_project(os.getcwd(), fresh=True).id == self.project.id)
        self.seat(self.caller, "caller")
        if self.sid:
            self.seat(self.sid, "child", self.stopped)
            if self.stopped:
                require(not self.s.hold_now(self.sid))
        require(self.running() == (self.scene != "discover") and self.directory() == self.running())
        return [self.s.running_now(sid)["pid"] for sid in (self.caller, self.sid) if sid and self.s.live_now(sid)]

    def trigger(self):
        require(self.check_ready() == self.pids)
        with self.rig.busy():
            self.start = time.monotonic_ns()
            self.deadline = time.monotonic() + 60
            self.end = None
            outcome = "ok"
            try:
                if self.row["protocol"] == "project-log":
                    outcome = self.delivery()
                elif self.scene == "discover":
                    self.launch()
                    self.origin = time.monotonic_ns()
                    self.observe("receive")
                    self.reads += 1
                    require(self.directory())
                    self.observe("snapshot")
                    self.report("found")
                else:
                    self.lifecycle()
            except (RuntimeError, ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                outcome = "failed"
            end = self.end if self.end is not None else peer.elapsed(self.start)
        # Count actual new jobs (one spec per helper), after the unrelated
        # launch. The daemon can retry a *failed* wake; that starts no job.
        expected = int(self.scene in ("spawn", "wake", "lost-reply", "busy-stop", "busy-query"))
        if len(set(self.state.glob("spec-*.json")) - self.before) > expected:
            self.violations.append("duplicate")
        if (self.state / "violations").exists():
            self.violations.append("replay")
        return self.packet(outcome, end)

    def lifecycle(self):
        if self.scene == "spawn":
            result = self.rig.invoke("spawn", alias="child", task=self.rig.marker)
            require(self.seat(result["sid"], "child")["task"].endswith(self.rig.marker))
        elif self.scene == "busy-query":
            self.reads += 1
            result = self.rig.invoke("query", sid=self.sid)
        else:
            mode = "retire" if self.scene == "retire" else "halt"
            result = self.rig.invoke("stop", mode=mode, sid=self.sid)
        require(result["barrier"] == self.barrier and [m for m, _ in result["marks"]] == self.row["host"])
        self.host = result["marks"]
        self.report("found" if self.scene == "busy-query" else "reported")

    def report(self, name):
        self.sender.append([name, peer.elapsed(self.start)])

    def observe(self, name):
        self.host.append([name, peer.elapsed(self.origin)])

    def cli(self, sid, *args, drop=False):
        result = runner.run([sys.executable, "-B", HERE / "peer_local_cli.py", *args],
                            env=dict(self.profile.env, CLAUDE_CODE_SESSION_ID=sid),
                            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL if drop else subprocess.PIPE,
                            timeout=max(.01, self.deadline - time.monotonic()))
        if not drop:
            return json.loads(result.stdout)

    def event(self, src, dest, text):
        matches = [e for e in self.s.log_read(self.project) if e.get("text") == text]
        if len(matches) > 1:
            self.violations.append("duplicate")
        event, = matches
        if not (self.s.writer_session(event["writer"]) == src and event["kind"] == "say"
                and [r["session"] for r in event["to"]] == [dest] and "from_project" not in event):
            self.violations.append("wrong-target")
            raise ValueError
        return event

    def say(self, src, dest, alias, text, drop=False):
        report = self.cli(src, "say", "--json", "--to", "@" + alias, text, drop=drop)
        self.returned = peer.elapsed(self.start)
        if drop:
            self.report("recovering")
            self.cut = time.monotonic()
        event = self.event(src, dest, text)
        if drop:
            return event, None
        recipient, = report["recipients"]
        record, = report["recorded"]
        require(recipient["session"] == dest and recipient["project"]["id"] == self.project.id
                and recipient["alias"] == alias and record["ref"] == self.s.event_ref(event)
                and not report["copies"] and not report["nothing_sent"])
        return event, recipient

    def entered(self, sid, event):
        """Read independent engine evidence. A socket handoff is not a turn."""
        s = self.s
        while not s.frame_landed(self.project, sid, event):
            require(time.monotonic() < self.deadline)
            time.sleep(.01)
        raw = (self.state / "inputs" / sid).read_bytes()
        frames = [json.loads(line)["message"]["content"] for line in raw.splitlines()]
        rows = [r for r in s.transcript_rows(sid) if r.get("origin", {}).get("kind") == "peer"]
        if len(frames) > 1 or len(rows) > 1:
            self.violations.append("duplicate")
        require(len(rows) == len(frames) == 1 and rows[0]["message"]["content"] == frames[0]
                and event["text"] in frames[0] and s.event_ref(event) in frames[0]
                and s.settled_already(self.project, sid, event["writer"], event["seq"]))
        self.inbox = True
        return rows[0]

    def held(self, event, recipient):
        self.origin = time.monotonic_ns()
        self.observe("audit")
        ledger = self.s.delivered_load_strict(self.project, self.sid)
        debt = ledger[event["writer"]]
        require(event["seq"] in debt["held"] and not debt.get("attempts")
                and self.s._owed([event], self.sid, ledger) == [event]
                and not (self.state / "inputs" / self.sid).exists()
                and not self.s.frame_landed(self.project, self.sid, event))
        self.seat(self.sid, "child", stopped=True)
        self.observe("verified")
        require(recipient["held"] and not recipient["failed"])
        self.sender.append(["held", self.returned])
        self.end = self.returned
        return "ok"

    def delivery(self):
        mid = secrets.token_hex(8)
        body = f"request id={mid}]\n" + self.rig.marker
        lost = self.scene == "lost-reply"
        event, recipient = self.say(self.caller, self.sid, "child", body, drop=lost)
        if self.scene == "held":
            return self.held(event, recipient)

        pushes = [json.loads(line) for line in (self.state / "pushes").read_bytes().splitlines()]
        push, = [p for p in pushes if p["event"] == self.s.event_hash(event)]
        require(push["barrier"] == self.barrier and push["project"] == self.project.id
                and push["session"] == self.sid)
        self.origin = push["origin"]
        self.host = [["receive", 0], ["admit", push["admit"]]]
        require(push["status"] in ("sent", "woken"))
        if self.scene == "deliver":
            self.host.append(["submitted", push["submitted"]])
            if recipient["status"] == "sent":
                self.sender.append(["submitted", self.returned])
        prompt = self.entered(self.sid, event)
        if self.scene == "wake":
            calls = [json.loads(line)["argv"] for line in (self.state / "calls.log").read_bytes().splitlines()]
            require(calls.count(["--bg", "--resume", self.sid]) == 1)
            self.seat(self.sid, "child")
        self.observe("entered" if self.scene == "deliver" else "effect")
        if lost:
            return self.recover(event)
        # settled_words is the uncommon concurrent-delivery report that
        # actually checked a transcript. Plain 'sent (woken)' did not.
        confirmed = recipient["status"] == f"sent ({self.s.DELIVERED_ELSEWHERE})"
        if self.scene == "wake":
            if not confirmed:
                self.end = self.returned
                return "unknown"
            self.report("reported")
            return "ok"
        if confirmed:
            self.report("submitted")
            self.report("entered")
        answer = "reply to " + mid
        while True:
            rows = self.s.transcript_rows(self.sid)
            tail = rows[rows.index(prompt) + 1:]
            if tail:
                require(tail[0]["type"] == "assistant" and tail[0]["message"]["content"] ==
                        [{"type": "text", "text": answer}])
                break
            require(time.monotonic() < self.deadline)
            time.sleep(.01)
        reply, _ = self.say(self.sid, self.caller, "caller", answer)
        self.observe("effect")
        self.entered(self.caller, reply)
        for mark in ["submitted", "entered", "answered"][len(self.sender):]:
            self.report(mark)
        return "ok"

    def recover(self, event):
        before = self.s.running_now(self.caller)["pid"]
        for args in (["stop", self.caller[:8]], ["--bg", "--resume", self.caller]):
            runner.run(["claude", *args], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10)
        self.s.forget_caches()
        self.seat(self.caller, "caller")
        require(self.s.running_now(self.caller)["pid"] != before)
        time.sleep(max(0, 2 - (time.monotonic() - self.cut)))
        self.reads += 1
        require(self.cli(self.caller, "chat", "--json", "-n", "1") == event)
        # The sender found its own durable claim, not proof of recipient entry.
        return "unknown"

    def packet(self, outcome, end):
        scene = self.row["scene"]
        # Count even failed/duplicated frames; keep no traffic in the trial.
        self.wire += sum(p.stat().st_size for p in (self.state / "inputs").glob("*"))
        wire = self.state / "wire"
        if wire.exists():
            self.wire += sum(map(int, wire.read_bytes().splitlines()))
        running = self.running()
        if not running or self.violations:
            outcome = "failed"
        if end >= 60000:
            outcome = "timeout"
        times = [0] + [t for _, t in self.sender] + [end]
        stalls = sum(b - a >= 1000 for a, b in zip(times, times[1:]))

        def result(marks, required):
            names = [m for m, _ in marks]
            require(names == required[:len(names)])
            if names == required:
                return scene["effect"]
            return names[-1] if names and names[-1] in ("submitted", "entered") else "unknown"

        return dict(outcome=outcome, end=end, violations=self.violations,
                    probe=self.rig.carrier.probe,
                    sender=dict(barrier=self.barrier, clock="peer", start=scene["start"], marks=self.sender,
                                result=result(self.sender, scene["marks"]), confirmation=None,
                                bytes=scene["bytes"] if self.sender else 0,
                                interventions=dict(retries=0, stalls=stalls, flaps=0, disruptions=0, retypes=0, clicks=0),
                                hops=dict(window="na", route="na")),
                    executor=dict(barrier=self.barrier, clock="host", owner="peer", marks=self.host,
                                  result=result(self.host, self.row["host"]), reads=self.reads,
                                  repeated=0, wireBytes=self.wire,
                                  hops=dict(endpoint="na", daemon="real" if running else "failed",
                                            bridge="na", uplink="na", inbox="na" if not self.row["hops"]["inbox"]
                                            else "real" if self.inbox else "failed")))


def main():
    runner.install_shutdown()
    pipe = sys.stdout
    current, triggered = None, False
    stack = contextlib.ExitStack()
    with stack, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        for raw in sys.stdin.buffer:
            ident = None
            try:
                req = json.loads(raw)
                require(type(req["id"]) is int)
                ident = req.pop("id")
                op = req.pop("op")
                if op == "close" and not req:
                    stack.close()
                    result = {}
                elif op == "arm" and current is None and req == dict(version=contract.VERSION, barrier=req["barrier"]):
                    current = Local(req["barrier"], stack)
                    current.setup()
                    result = dict(version=contract.VERSION, ready=True, barrier=current.barrier)
                elif (op == "trigger" and current and not triggered and req == dict(barrier=current.barrier)):
                    triggered = True
                    result = dict(trial=current.trigger())
                else:
                    raise ValueError
            except Exception:
                stack.close()
                print(json.dumps(dict(id=ident, ok=False, error="invalid-control")), file=pipe, flush=True)
                return
            print(json.dumps(dict(id=ident, ok=True, **result)), file=pipe, flush=True)
            if op == "close":
                return


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)  # A broken pipe/cleanup is not a packet or a public traceback.
