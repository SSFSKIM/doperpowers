"""RW2 peer producer. Run with a single X1 barrier. All homes are throwaway.

This is an isolated fixture, NOT a relay benchmark. An RL10 peer door, the
target slot, projection transport and project replication are stand-ins.
The real clients, Rpcs ledger and executors, keep_org, deliver_next and
inbox sockets run against wake_engine.py's synthetic background processes.
The daemon loop and continuous uplink aren't running. No MAWS idle expiry,
native open, live provider, OS comparison or hardware evidence here.
"""
import concurrent.futures
import contextlib
import fcntl
import json
import os
from pathlib import Path
import secrets
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

import runner
from contract import record, trial

TESTS = Path(__file__).resolve().parents[1]
CALLER = "ref_self_00000000000001"
TARGET = "ref_macb_00000000000001"
HUB = {"org": "org-1", "url": "https://hub.invalid"}


def org(online=True, marker=""):
    return {"t": "org", "hub_connected": True,
            "projects": [{"id": "proj-alpha", "name": "alpha", "kind": "hub", "retired": False}],
            "machines": [{"name": "mac-a", "online": True, "ref": CALLER},
                         {"name": "mac-b", "online": online, "ref": TARGET, "endpoint_peer_rpc": True,
                          "sminos_peer_rpc": True, "read_only": False, "allow_peer_rpc": True,
                          "ceiling": "auto", "owner_eligible": True,
                          "checkouts": [{"id": "proj-alpha", "name": "alpha", "path": marker}]}]}


def elapsed(start):
    return (time.monotonic_ns() - start + 999999) // 1000000


def line(obj):
    return (json.dumps(obj) + "\n").encode()


class WorkerFailure(RuntimeError):
    def __init__(self, verb, output):
        super().__init__("worker-" + verb)
        # A killed worker may have only a partial final line.
        lines = (output or b"").split(b"\n")
        self.witness = json.loads(lines[-2]) if len(lines) > 1 else None


class Profile:
    def __init__(self, root, machine, barrier, remote):
        self.home = root / machine
        self.barrier = barrier
        self.repo = self.home / "Developer/GitHub/alpha"
        self.engine = self.home / "e"
        self.run_lock = self.home / "sm/daemon/run.lock"
        bindir = self.home / "bin"
        for p in (self.repo, self.engine, self.run_lock.parent, bindir, self.home / ".claude/sessions"):
            p.mkdir(parents=True)
        (bindir / "claude").symlink_to(TESTS / "wake_engine.py")
        (bindir / "python3").symlink_to(sys.executable)
        self.env = dict(HOME=str(self.home), SMINOS_HOME=str(self.home / "sm"),
                        SMINOS_CHECKOUTS_DIR=str(self.repo.parent), TMPDIR=str(self.home),
                        PATH=f"{bindir}:/usr/bin:/bin:/usr/sbin:/sbin", GIT_CONFIG_NOSYSTEM="1",
                        SMINOS_TASK=str(TESTS / "task_standin.py"), SMINOS_THIN="0",
                        SMINOS_RL10=str(self.home / "offline"), PYTHONNOUSERSITE="1",
                        SMINOS_DEVCLOUD=str(TESTS / "devcloud_standin.py"), DAEMON_HOST=machine,
                        WAKE_ENGINE_STATE=str(self.engine), DAEMON_BOOT_ID="fixture",
                        SMINOS_POLL_INTERVAL="0.02", WAKE_ENGINE_MAX_LIFE="90", PYTHONDONTWRITEBYTECODE="1")
        self.call("setup", machine=machine, remote=remote)

    def call(self, verb, *, deadline=None, **fields):
        paths = [str(TESTS / "rw2"), str(TESTS), str(TESTS.parent / "skills/sminos/scripts")]
        code = f"import sys; sys.path[:0]={paths!r}; import peer_worker; peer_worker.isolated()"
        timeout = 30 if deadline is None else max(.01, deadline - time.monotonic())
        try:
            result = runner.run([self.home / "bin/python3", "-I", "-B", "-c", code],
                                input=line(dict(fields, verb=verb, barrier=self.barrier)),
                                capture_output=True, timeout=timeout, check=True, cwd=self.repo, env=self.env)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise WorkerFailure(verb, exc.stdout) from None
        return json.loads(result.stdout.splitlines()[-1])


class Carrier:
    """Shaped JSON stand-in, not a measured network or mawsd."""
    def __init__(self, path, barrier):
        self.remote = path != "local"
        self.delay, self.bps = (.1, 10e6) if path.endswith("impaired") else (.02, 100e6)
        self.wire = 0
        self.probe = dict(barrier=barrier, path=path, ageMs=0, rtt=[])

    def send(self, frame):
        if not self.remote:
            return frame
        data = line(frame)
        self.wire += len(data)
        time.sleep(self.delay + 8 * len(data) / self.bps)
        return json.loads(data)

    def calibrate(self):
        self.first = time.monotonic_ns()
        if self.remote:
            for _ in range(5):
                start = time.monotonic_ns()
                self.send(self.send({}))
                self.probe["rtt"].append(elapsed(start))


class Door(socketserver.StreamRequestHandler):
    def handle(self):
        rig = self.server.rig
        hello = self.rfile.readline()
        rig.carrier.wire += len(hello)
        frame = json.loads(hello)
        if frame["t"] != "peer-hello" or frame["token"] != rig.token:
            return
        welcome = line({"t": "peer-welcome", "protocol": {"major": 1, "minor": 0}, "ref": CALLER,
                        "name": "mac-a", "hub_connected": True, "peers_supported": True})
        rig.carrier.wire += len(welcome)
        self.wfile.write(welcome)
        wire = self.rfile.readline()
        rig.carrier.wire += len(wire)
        if not wire:  # A fixture may only be checking the live welcome.
            return
        frame = json.loads(wire)
        arrived = time.monotonic_ns()
        queued = rig.slot.locked()
        with rig.slot:
            wait = elapsed(arrived) if queued else 0
            try:
                if frame.get("rpc") == "peer.stop" and frame["args"]["session"] != rig.sid:
                    raise RuntimeError("changed-seat")
                witness = rig.target.call("rpc", frame=rig.carrier.send(frame))
            except Exception as error:
                rig.error = error
                return
            reply = line(rig.carrier.send(witness.pop("reply")))
            rig.carrier.wire += len(reply)
            witness["diag"]["slotWaitMs"] = wait
            if frame.get("args", {}).get("alias") != "other":
                rig.witness = witness
            self.wfile.write(reply)


class Rig:
    def __init__(self, row, barrier, ordinal):
        self.row = row
        self.barrier = barrier
        self.marker = record(ordinal, 0)
        self.scene = row["scene"]["id"].split("/")[1]
        self.carrier = Carrier(row["path"], barrier)
        self.remote = self.carrier.remote
        self.slot = threading.Lock()
        self.marks = []
        self.start = None
        self.diag = {}
        self.error = self.witness = None

    def arm(self):
        # Setup may itself have called peer.stop. Its mark names are
        # identical to a wake's; only post-barrier observations count.
        self.witness = None
        self.start = time.monotonic_ns()
        self.carrier.wire = 0
        if self.remote:
            self.carrier.probe["ageMs"] = elapsed(self.carrier.first)

    def mark(self, name):
        self.marks.append([name, elapsed(self.start)])

    def listen(self, root, stack):
        path = str(root / "door")
        server = stack.enter_context(socketserver.ThreadingUnixStreamServer(path, Door))
        server.rig = self
        self.token = secrets.token_hex(32)
        info = self.sender.home / "rl10.json"
        info.write_bytes(line(dict(socket=path, pid=os.getpid(), token=self.token, protocol=1, build="fixture")))
        info.chmod(0o600)
        self.sender.env["SMINOS_RL10"] = str(info)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        stack.callback(server.shutdown)

    def invoke(self, verb, **args):
        try:
            return self.sender.call(verb, caller=self.caller, remote=self.remote, **args)
        except RuntimeError:
            if self.error:
                raise self.error
            raise

    def mirror(self, src, dest, sid):
        if self.remote:
            events = src.call("joined", sid=sid)["events"]
            if not events:
                raise RuntimeError("no-membership")
            dest.call("mirror", events=events)

    def run(self, root, stack):
        self.sender = Profile(root, "mac-a", self.barrier, self.remote)
        stack.callback(self.sender.call, "cleanup")
        self.target = self.sender
        if self.remote:
            self.target = Profile(root, "mac-b", self.barrier, True)
            stack.callback(self.target.call, "cleanup")
            self.listen(root, stack)
        self.caller = self.sender.call("spawn", remote=False, alias="caller", task="caller")["sid"]
        self.mirror(self.sender, self.target, self.caller)
        self.lock = stack.enter_context(self.sender.run_lock.open("a+"))
        if self.remote or self.scene != "discover":
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.carrier.calibrate()
        if self.scene == "discover":
            return self.discover()
        if self.scene == "spawn":
            self.arm()
        child = self.invoke("spawn", alias="child", task=self.marker)
        self.sid = child["sid"]
        if self.scene == "spawn":
            self.mark("reported")
            return self.packet(self.witness if self.remote else child)
        self.mirror(self.target, self.sender, self.sid)
        if self.scene in ("deliver", "held", "wake", "lost-reply"):
            return self.delivery()
        with self.busy():
            self.arm()
            if self.scene == "busy-query":
                result = self.invoke("query", claim=child.get("claim"), sid=self.sid)
                self.mark("found")
            else:
                mode = "retire" if self.scene == "retire" else "halt"
                result = self.invoke("stop", mode=mode, sid=self.sid)
                self.mark("reported")
            return self.packet(self.witness if self.remote else result)

    @contextlib.contextmanager
    def busy(self):
        if not self.scene.startswith("busy-"):
            yield
            return
        gate = self.target.engine / "barrier"
        launches = self.target.engine / "launches"
        before = launches.read_text()
        gate.touch()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            spawn = pool.submit(self.invoke, "spawn", alias="other", task="unrelated")
            try:
                deadline = time.monotonic() + 10
                while launches.read_text() == before:
                    if spawn.done() or time.monotonic() > deadline:
                        raise RuntimeError("busy-spawn-missing")
                    time.sleep(.01)
                held = time.monotonic_ns()

                def release():
                    self.diag["holdMs"] = elapsed(held)
                    gate.unlink()

                timer = threading.Timer(2, release)
                timer.start()
                try:
                    yield
                finally:
                    timer.join()
            finally:
                gate.unlink(missing_ok=True)
            if spawn.result()["sid"] == self.sid:
                raise RuntimeError("busy-spawn-collision")

    def discover(self):
        def ready():
            view = self.sender.call("directory", caller=self.caller)["hosts"]
            match = next(m for m in view[1] if bool(m.get("local")) != self.remote)
            if self.remote and match["start"]:
                if match["ref"] != TARGET or match["checkouts"][0]["path"] != self.marker:
                    raise RuntimeError("stale-listing")
            return match["start"] and len(line(view)) >= 256

        if self.remote:
            self.sender.call("project", remote=True, org=org(False))
        if ready():
            raise RuntimeError("already-ready")
        self.arm()
        if not self.remote:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        result = self.sender.call("project", remote=self.remote, org=self.carrier.send(org(True, self.marker)))
        if not ready():
            raise RuntimeError("missing-listing")
        self.mark("found")
        self.diag["readinessChanged"] = True
        return self.packet(result)

    def delivery(self):
        if self.scene in ("held", "wake"):
            self.invoke("stop", mode="halt", sid=self.sid)
        mid, reply_id = secrets.token_hex(8), secrets.token_hex(8)
        self.arm()
        event = self.sender.call("append", caller=self.caller, sid=self.sid, mid=mid, text=self.marker)["event"]
        events = [self.carrier.send(event)] if self.remote else []
        try:
            target = self.target.call("delivery", kind=self.scene, sid=self.sid, caller=self.caller,
                                      events=events, mid=mid, replyId=reply_id)
        except WorkerFailure as exc:
            self.witness = exc.witness
            raise
        self.witness = target
        self.carrier.wire += target.get("inboxBytes", 0)
        if self.scene in ("held", "wake"):
            # No native remote status path here: the stand-in transports
            # an explicit receipt correlated with this one project event.
            receipt = self.carrier.send(target["receipt"])
            if receipt != [mid, self.sid, self.row["scene"]["effect"]]:
                raise RuntimeError("wrong-receipt")
            self.diag["statusStandin"] = True
            self.mark("held" if self.scene == "held" else "reported")
        else:
            reply = target["reply"]
            if self.scene == "lost-reply":
                self.mark("recovering")
                cut = time.monotonic_ns()
                # Drop the original return transfer. Restart the synthetic
                # sending process and recover the reply from project history,
                # never peer-query and never a second append of the request.
                self.sender.call("restart", sid=self.caller, mid=mid)
                time.sleep(max(0, 2 - (time.monotonic_ns() - cut) / 1e9))
                self.diag.update(restartedSender=True, cutMs=elapsed(cut))
                query = self.carrier.send(dict(sid=self.sid, mid=reply_id))
                recovered = self.target.call("recover", **query)["reply"]
                if recovered != reply:
                    raise RuntimeError("changed-reply")
                reply = recovered
            events = [self.carrier.send(reply)] if self.remote else []
            result = self.sender.call("delivery", kind="return", sid=self.caller, mid=reply_id, events=events,
                                      original=mid, responder=self.sid)
            self.carrier.wire += result["inboxBytes"]
            self.diag["replies"] = result["diag"]["entries"]
            if self.scene == "deliver":
                # No earlier receipt at this peer. The first observation of
                # both milestones is its own inbox's matching actual answer.
                at = elapsed(self.start)
                self.marks.extend([[name, at] for name in ("submitted", "entered", "answered")])
            else:
                self.mark("reported")
        return self.packet(target)

    def packet(self, witness, failed=False):
        end = elapsed(self.start)
        marks = witness["marks"] if witness and witness["barrier"] == self.barrier else []
        if [name for name, _ in marks] != self.row["host"][:len(marks)]:
            marks = []
        observed = len(marks) == len(self.row["host"])
        if not observed and not failed:
            raise RuntimeError("missing-host-evidence")
        if observed:
            self.diag.update(witness.get("diag", {}))
        times = [0] + [at for _, at in self.marks] + [end]
        stalls = sum(b - a >= 1000 for a, b in zip(times, times[1:]))
        scene = self.row["scene"]
        reading = scene["effect"] == "observed"
        remote = "standin" if self.remote else "na"
        sender = dict(barrier=self.barrier, clock="peer", start=scene["start"], marks=self.marks,
                      bytes=scene["bytes"] if self.marks else 0, confirmation=None,
                      result=scene["effect"] if self.marks and self.marks[-1][0] == scene["marks"][-1] else "unknown",
                      interventions=dict(retries=0, stalls=stalls, flaps=0, disruptions=0, retypes=0, clicks=0),
                      hops=dict(window="na", route=remote))
        progress = marks[-1][0] if marks and marks[-1][0] in ("submitted", "entered") else "unknown"
        inbox = "real" if observed or progress != "unknown" else "failed"
        executor = dict(barrier=self.barrier, clock="host", owner="peer", marks=marks,
                        result=scene["effect"] if observed else progress, reads=int(observed and reading),
                        repeated=0, wireBytes=self.carrier.wire,
                        hops=dict(endpoint=remote, daemon="standin", bridge="na", uplink=remote,
                                  inbox=inbox if self.row["hops"]["inbox"] else "na"))
        return dict(sender=sender, executor=executor, probe=self.carrier.probe,
                    outcome="failed" if failed else "ok", end=end,
                    violations=[], diagnostics=self.diag)


def release_probe():
    """Sminos side only: B release marker → debt → first reacquisition.
    The synthetic owner requests both transitions, not MAWS's idle policy.
    """
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="rw2-") as tmp, contextlib.ExitStack() as stack:
        local = Profile(Path(tmp).resolve(), "mac-a", None, False)
        stack.callback(local.call, "cleanup")
        sender = local.call("spawn", remote=False, alias="caller", task="send")["sid"]
        child = local.call("spawn", remote=False, alias="child", task="stand-in")["sid"]
        local.call("release", sid=child)
        mid = secrets.token_hex(8)
        local.call("append", sid=child, caller=sender, text="held across release", mid=mid)
        return local.call("reacquire", sid=child, mid=mid)


def run(barrier):
    row, ordinal = trial(barrier)
    if row["sender"] != "peer":
        raise ValueError("not-peer-sender")
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="rw2-") as tmp, contextlib.ExitStack() as stack:
        rig = Rig(row, barrier, ordinal)
        try:
            return rig.run(Path(tmp).resolve(), stack)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            if rig.start is None:
                raise RuntimeError("peer-setup-failed") from None
            return rig.packet(rig.witness, failed=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: peer.py X1-BARRIER | --release-probe")
    try:
        result = release_probe() if sys.argv[1] == "--release-probe" else run(sys.argv[1])
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        sys.exit("invalid barrier or unavailable peer fixture")
    print(json.dumps(result))
