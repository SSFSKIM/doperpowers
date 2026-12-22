"""One local X1 peer control. Private pipe, disposable scratch daemon, no hub.

The local lifecycle authorities are synchronous (not loopback RPC). For say,
let the unmodified CLI use daemon run's executor and observe its real push.
The job is scripted; the transcript, socket, delivery ledger and reply are not.
"""
import concurrent.futures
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

    def note(project, session, e, stage, status=None):
        # A failed observer loses the witness; do not fail a real push.
        with contextlib.suppress(OSError), (state / "pushes").open("ab") as out:
            out.write(peer.line(dict(barrier=barrier, project=project.id, session=session,
                                     event=s.event_hash(e), origin=worker.origin,
                                     at=peer.elapsed(worker.origin), stage=stage, status=status)))

    def received(project, member, *args, **kwargs):
        worker.origin = time.monotonic_ns()
        try:
            result = deliver(project, member, *args, **kwargs)
            for event, status in result["outcomes"]:
                if s.hold_why(status):
                    note(project, member.session, event, "held", str(status))
            return result
        finally:
            worker.origin = None

    def admitted(project, member, session, e, *args, **kwargs):
        if getattr(worker, "origin", None) is None:
            return push(project, member, session, e, *args, **kwargs)
        note(project, session, e, "admit")
        status = push(project, member, session, e, *args, **kwargs)
        note(project, session, e, "push", status)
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
        self.daemon_witness = row["protocol"] != "project-log"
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
            if self.scene == "held":
                # The real policy holds approval-mode work. Ordinary halt
                # refuses this mode; explicitly stop only our pinned job.
                args = sminos.build_parser().parse_args(["spawn", "child", self.rig.marker,
                                                         "--permission-mode", "default"])
                sminos.normalize_spawn_args(args)
                self.sid = self.rig.sid = sminos.spawn_here(args)["session"]
                self.seat(self.sid, "child")
                runner.run([sys.executable, "-B", SCRIPTS / "sminos_cli.py", "stop-thread",
                            "--mode", "halt", "--force", "@" + self.sid[:8]],
                           stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30)
            elif self.scene != "spawn":
                self.sid = self.rig.sid = self.rig.invoke("spawn", alias="child", task=self.rig.marker)["sid"]
                if self.scene == "wake":
                    # As with X2 idleExit: let the launch turn finish, then
                    # exit only that synthetic process, no sminos halt.
                    import spawn
                    spawn.launch_turn(self.sid, self.seat(self.sid, "child"))
                    require(sminos.running_now(self.sid)["status"] == "idle")
                    runner.run(["claude", "stop", self.sid[:8]], stdin=subprocess.DEVNULL,
                               capture_output=True, check=True, timeout=10)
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
                why = "mode" if self.scene == "held" else ""
                require(self.s.hold_now(self.sid) == why and self.s.wake_refusal(self.sid, self.sid) == why)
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
        # Count actual new jobs (one spec per helper) after any unrelated
        # launch. A held job must have started no helper at all.
        expected = int(self.scene in ("spawn", "wake", "lost-reply", "busy-stop", "busy-query"))
        if len(set(self.state.glob("spec-*.json")) - self.before) > expected:
            self.violations.append("duplicate")
        if self.row["protocol"] == "project-log":
            try:
                self.audit()
            except (RuntimeError, ValueError, KeyError, TypeError, OSError):
                outcome = "failed"
        if (self.state / "violations").exists():
            self.violations.append("replay")
        return self.packet(outcome, end)

    def lifecycle(self):
        try:
            self.lifecycle_call()
        except peer.WorkerFailure as exc:
            witness = exc.witness
            if witness and witness["barrier"] == self.barrier:
                self.host = witness["marks"]
            raise

    def lifecycle_call(self):
        def measured(verb, **fields):
            return self.rig.invoke(verb, deadline=self.deadline, progress=True, **fields)

        if self.scene == "spawn":
            result = measured("spawn", alias="child", task=self.rig.marker)
            require(self.seat(result["sid"], "child")["task"].endswith(self.rig.marker))
        elif self.scene == "busy-query":
            self.reads += 1
            result = measured("query", sid=self.sid)
        else:
            mode = "retire" if self.scene == "retire" else "halt"
            result = measured("stop", mode=mode, sid=self.sid)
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
        if not matches:
            return None
        event = matches[0]
        if not (self.s.writer_session(event["writer"]) == src and event["kind"] == "say"
                and [r["session"] for r in event["to"]] == [dest] and "from_project" not in event):
            self.violations.append("wrong-target")
            raise ValueError
        return event

    def receipt(self, report, event, dest, alias):
        recipient, = report["recipients"]
        record, = report["recorded"]
        require(recipient["session"] == dest and recipient["project"]["id"] == self.project.id
                and recipient["alias"] == alias and record["ref"] == self.s.event_ref(event)
                and not report["copies"] and not report["nothing_sent"])
        return recipient

    def stamps(self, event):
        path = self.state / "pushes"
        if not path.exists():
            return []
        key = self.s.event_hash(event)
        stamps = [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
                  if line.endswith(b"\n")]
        return [p for p in stamps if p["event"] == key and p["barrier"] == self.barrier
                and p["project"] == self.project.id and p["session"] == event["to"][0]["session"]]

    def wait(self, read):
        while not (value := read()):
            require(time.monotonic() < self.deadline)
            time.sleep(.01)
        return value

    def decision(self, event, stage):
        # The daemon writes admission before pushing and the result before
        # answering its client. A caller may fail without a response at all.
        seen = self.wait(lambda: next((p for p in self.stamps(event) if p["stage"] == stage), None))
        self.daemon_witness = True
        return seen

    def entered(self, sid, event):
        """Read independent engine evidence. A socket handoff is not a turn."""
        s = self.s
        self.wait(lambda: s.frame_landed(self.project, sid, event))
        raw = (self.state / "inputs" / sid).read_bytes()
        frames = [json.loads(line)["message"]["content"] for line in raw.splitlines()]
        rows = [r for r in s.transcript_rows(sid) if r.get("origin", {}).get("kind") == "peer"]
        require(rows and frames and rows[0]["message"]["content"] == frames[0]
                and event["text"] in frames[0] and s.event_ref(event) in frames[0])
        self.inbox = True
        return rows[0]

    def held(self, event):
        require(self.decision(event, "held")["status"] == "held:mode")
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

    def recipient(self, ready, pool):
        # This observer alone reads the local sminos caches until joined.
        # Neither dispatch nor the scripted answer waits for CLI stdout.
        ready.set()
        event = self.request = self.wait(lambda: self.event(self.caller, self.sid, self.body))
        if self.scene == "held":
            return self.held(event)
        admit = self.decision(event, "admit")
        self.origin = admit["origin"]
        self.host = [["receive", 0], ["admit", admit["at"]]]
        push = self.decision(event, "push")
        require(push["origin"] == self.origin and push["status"] in ("sent", "woken"))
        if self.scene == "deliver":
            self.host.append(["submitted", push["at"]])
        prompt = self.entered(self.sid, event)
        if self.scene == "wake":
            calls = [json.loads(line)["argv"] for line in (self.state / "calls.log").read_bytes().splitlines()]
            require(calls.count(["--bg", "--resume", self.sid]) == 1)
            self.seat(self.sid, "child")
        self.observe("entered" if self.scene == "deliver" else "effect")
        if self.scene != "deliver":
            return

        def answer():
            rows = self.s.transcript_rows(self.sid)
            tail = rows[rows.index(prompt) + 1:]
            return tail and tail[0]

        row = self.wait(answer)
        require(row["type"] == "assistant" and row["message"]["content"] == [{"type": "text", "text": self.answer}])
        status = pool.submit(self.cli, self.sid, "say", "--json", "--to", "@caller", self.answer)

        def response():
            # Always take one final look after CLI exit, even on lost output.
            done = status.done()
            reply = self.event(self.sid, self.caller, self.answer)
            require(reply or not done)
            return reply

        reply = self.wait(response)
        self.observe("effect")
        self.entered(self.caller, reply)
        self.answered = peer.elapsed(self.start)
        require(not self.receipt(status.result(), reply, self.caller, "caller")["failed"])

    def delivery(self):
        mid = secrets.token_hex(8)
        self.body, self.answer = f"request id={mid}]\n" + self.rig.marker, "reply to " + mid
        self.request = self.answered = None
        lost = self.scene == "lost-reply"
        ready = threading.Event()
        failed = False
        report = None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            target = pool.submit(self.recipient, ready, pool)
            ready.wait()
            self.start = time.monotonic_ns()
            self.deadline = time.monotonic() + 60
            try:
                report = self.cli(self.caller, "say", "--json", "--to", "@child", self.body, drop=lost)
            except (OSError, ValueError, subprocess.SubprocessError):
                failed = True
            except BaseException:
                self.deadline = 0  # release the observer on controller shutdown
                raise
            returned = peer.elapsed(self.start)
            if lost:
                self.cut = time.monotonic()
                self.sender.append(["recovering", returned])
                recovered = None
                try:
                    recovered = self.recover()
                except (OSError, ValueError, subprocess.SubprocessError):
                    failed = True
                self.end = peer.elapsed(self.start)
            try:
                target.result()
            except (RuntimeError, ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
                failed = True
        if lost:
            # Only now may we invalidate the observer's in-process caches.
            self.s.forget_caches()
            self.seat(self.caller, "caller")
            require(self.s.running_now(self.caller)["pid"] != self.pids[0])
            require(self.request and recovered == self.request)
            # A durable request is not proof of recipient entry to the sender.
            return "failed" if failed else "unknown"

        recipient = None
        if report and self.request:
            try:
                recipient = self.receipt(report, self.request, self.sid, "child")
            except (KeyError, TypeError, ValueError):
                failed = True
        if not recipient or recipient["failed"]:
            failed = True
        # Plain 'sent (woken)' does not confirm entry. Only the concurrent
        # delivery report comes from settled_words checking the transcript.
        status = recipient and recipient["status"]
        confirmed = status == f"sent ({self.s.DELIVERED_ELSEWHERE})"
        self.end = returned
        if self.scene == "held":
            if recipient and recipient.get("held"):
                self.sender.append(["held", returned])
        elif self.scene == "wake":
            if confirmed and len(self.host) == 3 and self.host[-1][1] <= returned + 1:
                self.sender.append(["reported", returned])
        else:
            if self.answered is None or returned < self.answered:
                if (status == "sent" or confirmed) and len(self.host) >= 3:
                    self.sender.append(["submitted", returned])
                if confirmed and len(self.host) >= 4 and self.host[3][1] <= returned + 1:
                    self.sender.append(["entered", returned])
            if self.answered is None and time.monotonic() >= self.deadline:
                self.end = peer.elapsed(self.start)
            if self.answered is not None:
                self.end = max(returned, self.answered)
                for mark in ["submitted", "entered", "answered"][len(self.sender):]:
                    self.sender.append([mark, self.answered])
        if failed:
            return "failed"
        return "ok" if len(self.sender) == len(self.row["scene"]["marks"]) else "unknown"

    def audit(self):
        """Recount both legs even on a failed or unknown suffix. Off clock."""
        events = self.s.log_read(self.project)
        for text, sid in ((self.body, self.sid), (self.answer, self.caller)):
            matches = [e for e in events if e.get("text") == text]
            pushes = [p for e in matches for p in self.stamps(e)
                      if p["stage"] == "push" and p["status"] in self.s.PUSHED]
            path = self.state / "inputs" / sid
            frames = path.read_bytes().splitlines() if path.exists() else []
            inbox = sum(text in json.loads(line)["message"]["content"] for line in frames)
            rows = self.s.transcript_rows(sid)
            entries = sum(text in r["message"]["content"] for r in rows if r.get("origin", {}).get("kind") == "peer")
            counts = [len(matches), len(pushes), inbox, entries]
            if sid == self.sid:
                counts.append(sum(r["message"]["content"] == [{"type": "text", "text": self.answer}]
                                  for r in rows if r.get("type") == "assistant"))
            if max(counts) > 1 and "duplicate" not in self.violations:
                self.violations.append("duplicate")
            if self.scene == "held" and any(counts[1:]):
                self.violations.append("false-state")
            if entries and not all(self.s.settled_already(self.project, sid, e["writer"], e["seq"]) for e in matches):
                self.violations.append("gap")

    def recover(self):
        # Use only subprocesses while the recipient owns the local caches.
        for args in (["stop", self.caller[:8]], ["--bg", "--resume", self.caller]):
            remaining = self.deadline - time.monotonic()
            require(remaining > 0)
            runner.run(["claude", *args], stdin=subprocess.DEVNULL, capture_output=True,
                       check=True, timeout=min(10, remaining))
        time.sleep(max(0, min(self.cut + 2, self.deadline) - time.monotonic()))
        require(time.monotonic() < self.deadline)
        self.reads += 1
        return self.cli(self.caller, "chat", "--json", "-n", "1")

    def packet(self, outcome, end):
        scene = self.row["scene"]
        # Count even failed/duplicated frames; keep no traffic in the trial.
        self.wire += sum(p.stat().st_size for p in (self.state / "inputs").glob("*"))
        wire = self.state / "wire"
        if wire.exists():
            self.wire += sum(map(int, wire.read_bytes().splitlines()))
        running = self.running()
        if not running or not self.daemon_witness or self.violations:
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
                                  hops=dict(endpoint="na", daemon="real" if running and self.daemon_witness else "failed",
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
