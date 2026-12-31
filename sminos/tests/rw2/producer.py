"""Private rw-x2.2 JSONL controller. One scratch machine per process."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

import contract
import runner
from observe import proof
from attempt import Attempt
from terminal import Terminal
from pace import Stream

MISSING = object()
HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
SCRIPTS = TESTS.parent / "skills/sminos/scripts"
CLI = [sys.executable, "-B", str(SCRIPTS / "sminos.py")]


class Invalid(Exception):
    pass


def require(value, reason="invalid-request"):
    if not value:
        raise Invalid(reason)


def scratch(path):
    p = Path(path)
    require(p.is_absolute() and p.is_dir() and not p.is_symlink(), "not-scratch")
    resolved = p.resolve()
    # TMPDIR is caller-controlled (often the profile), not authority to
    # use that directory as a machine home.
    system_tmp = Path("/tmp").resolve() in resolved.parents
    mac_tmp = sys.platform == "darwin" and re.fullmatch(r"/private/var/folders/[^/]+/[^/]+/T/.+", str(resolved))
    require(resolved.stat().st_uid == os.getuid() and (system_tmp or mac_tmp), "not-scratch")
    return resolved


class Producer:
    def __init__(self):
        self.daemon = self.temp = None
        self.generation = 0
        self.terminals = {}
        self.attempts = {}
        self.trains = {}
        self.delays = {}
        self.endpoint = "na"
        self.used = set()
        self.rpc_slot = None

    def start(self, **fields):
        require(not self.temp, "already-started")
        with runner.rollback(self.close):
            return self._start(**fields)

    def _start(self, version, catalog, sminosHome, userData, claudeConfigDir, rl10Path, machine, member, peerTarget=None, endpoint=None):
        require(not self.temp and version == contract.VERSION, "wrong-version")
        contract.validate(catalog)
        self.home = scratch(sminosHome)
        user, cfg = scratch(userData), scratch(claudeConfigDir)
        require(self.home.name.startswith("mws-") and self.home.stat().st_mode & 0o077 == 0
                and not (self.home / "daemon").exists() and cfg == user / "claude-config", "not-scratch")
        require(not any(p.is_symlink() for root in (self.home, cfg) for p in root.rglob("*")),
                "unsafe-link")
        require(isinstance(machine, str) and re.fullmatch(r"[\w.-]+", machine))
        self.remote = rl10Path is not None
        self.owner = member
        self.connection = None
        require(self.remote == bool(member) and (self.remote or member is None))
        self.peer_target = peerTarget
        if peerTarget is not None:
            require(self.remote and set(peerTarget) == {"machine", "ref", "org", "cwd", "project"}
                    and peerTarget["machine"] != machine and re.fullmatch(
                        r"(/private)?/tmp/rw2-[a-z0-9_-]+/work", peerTarget["cwd"]), "bad-peer-binding")
        if self.remote:
            self.rl10 = user / "mawsd/endpoint/rl10.json"
            require(Path(rl10Path).resolve() == self.rl10 and self.rl10.is_file(), "wrong-binding")
            data = self.binding(endpoint)
            self.endpoint = "standin" if endpoint["build"] == "endpoint-standin" else "real"
            sock = Path(data["socket"]).resolve()
            require(sock == self.rl10.with_suffix(".sock") and sock.is_socket(), "wrong-socket")
        self.temp = tempfile.TemporaryDirectory(prefix="rw2-", dir="/tmp")
        self.root = Path(self.temp.name).resolve()
        self.cwd = self.root / "work"
        self.cwd.mkdir()
        self.env = dict(HOME=str(self.root), TMPDIR=str(self.root), SMINOS_HOME=str(self.home),
                        CLAUDE_CONFIG_DIR=str(cfg), MAWS_USER_DATA=str(user), DAEMON_HOST=machine,
                        PATH=os.pathsep.join((str(TESTS / "no-engine"), str(Path(sys.executable).parent),
                                              os.defpath)), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        SMINOS_DERIVE_EVERY="0", SMINOS_TASK=str(TESTS / "task_standin.py"),
                        SMINOS_DEVCLOUD=str(TESTS / "devcloud_standin.py"),
                        PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
                        PYTHONPATH=str(HERE / "observe"), RW2_ROOT=str(self.root),
                        SMINOS_RL10=str(self.rl10 if self.remote else self.root / "offline"))
        bindir = self.root / "bin"
        bindir.mkdir()
        (bindir / "claude").symlink_to(TESTS / "wake_engine.py")
        state = self.root / "jobs"
        state.mkdir()
        self.env.update(PATH=str(bindir) + os.pathsep + self.env["PATH"], WAKE_ENGINE_STATE=str(state),
                        WAKE_ENGINE_MAX_LIFE="600", SMINOS_CHECKOUTS_DIR=str(self.root))
        self.run(["git", "init", "-q"])
        if not self.remote:  # an idle page's close shows in time for a switch's arm, not a minute later
            self.env["SMINOS_BRIDGE_SUBSCRIBER_LEASE"] = "0.5"
        if self.remote:
            self.env.update(RW2_SOCKET=str(sock))
            self.daemon = subprocess.Popen([*CLI, "daemon", "run"], start_new_session=True,
                                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, env=self.env, cwd=self.cwd)
            self.reconnected(0, endpoint)
            identity = json.loads((self.home / "daemon/identity.json").read_bytes())
            require(identity["name"] == machine, "wrong-machine")
            if peerTarget:
                require(identity["org"] == peerTarget["org"] and identity["ref"] != peerTarget["ref"],
                        "wrong-enrollment")
            self.identity = identity
        self.run([*CLI, "project", "init", "--name", "workstation"] + (["--hub"] if self.remote else []))
        self.project = json.loads((self.cwd / ".smns").read_bytes())["project"]
        if self.remote:
            self.pin()
        return dict(version=contract.VERSION, generation=self.generation, cwd=str(self.cwd), project=self.project)

    def run(self, args):
        return runner.run(args, env=self.env, cwd=self.cwd, stdin=subprocess.DEVNULL,
                              capture_output=True, check=True, timeout=15)

    def binding(self, endpoint):
        require(isinstance(endpoint, dict) and type(endpoint.get("pid")) is int
                and endpoint["pid"] > 1 and isinstance(endpoint.get("build"), str)
                and (endpoint["build"] == "endpoint-standin" or re.fullmatch("[0-9a-f]{16}", endpoint["build"])),
                "unverified-endpoint")
        # MAWS attests the pid and file digest via machine.sock. Newer
        # hosts use their separate daemon.status version+commit on RL10.
        if "descriptor" in endpoint:
            require(endpoint["build"] != "endpoint-standin" and isinstance(endpoint["descriptor"], str)
                    and re.fullmatch(r"\S+\+\S+", endpoint["descriptor"]), "unverified-endpoint")
        require(self.rl10.resolve() == self.rl10, "wrong-binding")
        data = json.loads(self.rl10.read_bytes())
        require(data["pid"] == endpoint["pid"] and data["build"] == endpoint.get("descriptor", endpoint["build"])
                and Path(data["socket"]).resolve() == self.rl10.with_suffix(".sock"), "wrong-endpoint")
        return data

    def pin(self):
        from peer_guard import bind
        bind(self.root, self.identity, self.version, self.project, self.endpoint, self.env, self.owner)

    def drain(self):
        # An endpoint can see the bytes before the uplink loop handles the
        # successful-write callback. Wait off the measured path for its proof.
        writes = list(self.root.glob("write-" + (self.connection or "local") + "-*"))
        until = time.monotonic() + 1
        while any(path.exists() for path in writes) and time.monotonic() < until:
            time.sleep(.002)

    def reader(self, engine, wanted=None):
        self.drain()
        return proof.reader(self.root, engine, self.connection, wanted)

    def reconnected(self, generation, endpoint):
        require(self.daemon and generation == self.generation, "wrong-generation")
        self.binding(endpoint)
        require((endpoint["build"] == "endpoint-standin") == (self.endpoint == "standin"), "changed-provider")
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            require(self.daemon.poll() is None, "daemon-stopped")
            try:
                version = self.rl10.stat().st_mtime_ns
                ready = proof.load(self.root / "connected", {})
                if ready.get("version") == version and ready["connection"] != self.connection:
                    bound = self.binding(endpoint)
                    require(ready["pid"] == bound["pid"] and ready["build"] == bound["build"],
                            "wrong-generation")
                    if generation:
                        now = json.loads((self.home / "daemon/identity.json").read_bytes())
                        require(all(now[k] == self.identity[k] for k in ("name", "ref", "org", "enrolled")),
                                "changed-enrollment")
                    self.version, self.connection = version, ready["connection"]
                    if generation:
                        self.pin()
                    self.generation += 1
                    return dict(generation=self.generation)
            except FileNotFoundError:
                pass
            time.sleep(.02)
        raise Invalid("no-restatement")

    def terminal(self, ordinal, size):
        require(type(ordinal) is int and 0 <= ordinal < 40 and size in ("small", "long"))
        return self.attach(ordinal, size, str(uuid.uuid4()))

    def spawnOn(self, caller, machine, ref, cwd, project):
        return self._spawn_on(caller, machine, ref, cwd, project, MISSING)

    def rpcSetupHalt(self, caller, machine, ref, cwd, project, barrier):
        return self._spawn_on(caller, machine, ref, cwd, project, barrier)

    def _spawn_on(self, caller, machine, ref, cwd, project, barrier):
        require(self.peer_target and caller in self.terminals and not self.terminals[caller].spawned
                and self.peer_target == dict(machine=machine, ref=ref, cwd=cwd, project=project,
                                              org=self.identity["org"]), "unbound-peer")
        identity = json.loads((self.home / "daemon/identity.json").read_bytes())
        require(identity == self.identity and self.rl10.stat().st_mtime_ns == self.version
                and Path(json.loads(self.rl10.read_bytes())["socket"]).resolve() == Path(self.env["RW2_SOCKET"]),
                "invalidated-initiator")
        require(not self.rpc_slot, "rpc-already-armed")
        command = [sys.executable, "-IB", str(HERE / "spawn.py"), "on", caller, machine, ref, cwd, project]
        if barrier is not MISSING:
            import rpc_controls
            action, ordinal = rpc_controls.scene(barrier)
            require(action in ("stop", "busy-stop") and self.terminals[caller].ordinal == ordinal
                    and barrier not in self.used and not (self.root / ("issued-" + caller)).exists()
                    and proof.write(self.root / "halt-setup", barrier, once=True), "not-halt-setup")
            command.append(barrier)
        result = runner.run(command, env=self.env, cwd=self.cwd, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=50)
        require(result.returncode != 78, "halt-ineligible")
        result.check_returncode()
        return json.loads(result.stdout)

    def peer(self, ordinal, engine=MISSING, alias=MISSING):
        require(type(ordinal) is int and 0 <= ordinal < 40 and (engine is MISSING) == (alias is MISSING))
        if self.rpc_slot:
            issued = self.rpc_slot.confirmed_seat
            require(issued == (engine, alias) and contract.trial(self.rpc_slot.plan["barrier"])[1] == ordinal,
                    "unconfirmed-rpc-seat")
            self.rpc_slot.verify()
        if engine is MISSING:
            caller = next((e for e, t in self.terminals.items() if not t.spawned), None)
            if not caller:
                caller = self.terminal(ordinal, "small")["engine"]
            args = ["spawn", caller]
        else:
            require(isinstance(engine, str) and str(uuid.UUID(engine)) == engine and engine not in self.terminals
                    and isinstance(alias, str) and re.fullmatch("[a-zA-Z0-9_.-]{1,128}", alias))
            require(self.remote)
            from peer_guard import verify
            verify(self.root)
            args = ["attach", engine, alias]
        with runner.rollback(self.close):
            pair = json.loads(self.run([sys.executable, "-IB", str(HERE / "spawn.py"), *args]).stdout)
            if self.remote:
                from peer_guard import verify
                verify(self.root)
            return self.attach(ordinal, "small", **pair)

    def attach(self, ordinal, size, engine, alias=None):
        def observed(event, facts):
            attempt = self.attempts.get(engine)
            if attempt and attempt.terminal.engine == engine:
                attempt.local(event, facts)

        term = Terminal(self.env, self.cwd, engine, ordinal, size, observed)
        term.size, term.alias = size, alias or engine[:8]
        require(not os.path.lexists(term.sock), "bridge-exists")
        with runner.rollback(term.close):
            term.start(spawned=alias is not None)
            self.record(term)
        self.terminals[engine] = term
        return dict(engine=engine, project=self.project, cwd=str(self.cwd), alias=term.alias)

    def record(self, term):
        engine = term.engine
        payload = dict(hook_event_name="SessionStart", source="startup", session_id=engine,
                       transcript_path=str(term.path), cwd=str(self.cwd))
        runner.run([*CLI, "record"], env=self.env, cwd=self.cwd, check=True, capture_output=True,
                       input=json.dumps(payload).encode(), timeout=15)

    def member(self, engine, app, cwd):
        require(cwd == str(self.cwd) and engine not in self.terminals and str(uuid.UUID(engine)) == engine
                and re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", app), "wrong-member")
        self.run([sys.executable, "-IB", str(HERE / "member.py"), engine, app])
        return {}

    def child(self, engine):
        return {"agent": self.terminals[engine].child()}

    def request(self, engine):
        attempt = self.attempts.get(engine)
        if attempt and engine == attempt.terminal.engine and attempt.selection["action"] == "request":
            attempt.local("receive", {})
        return {"request": self.terminals[engine].request()}

    def stream(self, engine):
        self.terminals[engine].arm("stream")
        return {}

    def chunk(self, engine, index):
        self.terminals[engine].chunk(index)
        return {}

    def endStream(self, engine):
        self.terminals[engine].end_stream()
        return {}

    def armStream(self, engine, barriers):
        require(engine not in self.attempts and engine not in self.trains
                and not self.used.intersection(barriers), "already-armed")
        self.trains[engine] = Stream(self, self.terminals[engine], barriers)
        self.used.update(barriers)
        return {}

    def emit(self, engine):
        train = self.trains[engine]
        require(train.start is None)
        train.emit()
        return {}

    def finishStream(self, engine):
        train = self.trains[engine]
        require(train.start is not None)
        train.thread.join(58)
        if train.thread.is_alive():
            train.close()
        self.drain()
        result = train.collect()
        train.close()
        del self.trains[engine]
        return result

    def arm(self, barrier, engine, hold, opId=None, sub=None):
        require(engine not in self.attempts and engine not in self.trains and barrier not in self.used, "already-armed")
        state = {}
        if contract.trial(barrier)[0]["scene"]["id"] == "A/switch":
            state["reader"] = self.held(engine, sub)
        self.attempts[engine] = Attempt(self, self.terminals[engine], barrier, hold, opId, sub)
        self.used.add(barrier)
        return state

    def held(self, engine, sub):
        """Whether the page switched away from still has its reader here. The page's word is `sub`, the reader it kept,
        or none; its close can still be on the way. Agree with it or refuse, never guess from the scene."""
        until = time.monotonic() + 3
        while sub is None and self.reader(engine) and time.monotonic() < until:
            time.sleep(.01)
        current = self.reader(engine, sub)
        require("reader" in current if sub else not current, "reader-disagrees")
        return "attached" if sub else "detached"

    def observe(self, op, barrier):
        attempt = next((a for a in self.attempts.values() if a.barrier == barrier), None)
        require(attempt, "wrong-barrier")
        if op == "status":
            return dict(generation=self.generation, **attempt.status())
        if op == "release":
            if attempt.status()["held"]:
                attempt.release()
            else:
                attempt.local("error", {})
            return {}
        try:
            self.drain()
            if attempt.remote and attempt.action == "decide":
                # The mod can consume a decision before its winning RPC
                # worker reads the 200. Do not race that proof at finish.
                until = time.monotonic() + 1
                while proof.busy(self.root, attempt.terminal.engine) and time.monotonic() < until:
                    time.sleep(.002)
            with attempt.terminal.lock:
                evidence = attempt.finish()
                final = attempt.final()
                if final["fault"]:
                    evidence["result"] = "failed"
                reader = None if final["fault"] else attempt.reader()
                complete = reader is not None and "older" in attempt.selection and any(
                    name == "older" for _, name, _ in attempt.events())
                return dict(executor=evidence, final=final, reader=reader, olderComplete=complete)
        finally:
            del self.attempts[attempt.terminal.engine]
            attempt.abandon()

    def delay(self, engine, stage, ms):
        require(self.endpoint == "standin" and stage in ("dispatch", "bridge")
                and type(ms) is int and 0 < ms <= 2000 and engine in self.terminals)
        self.delays[engine] = {stage: ms / 1000}
        return {}

    def releaseProbe(self, engine):
        require(engine in self.terminals)
        result = runner.run([*CLI, "release", engine], env=self.env, cwd=self.cwd,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        if result.returncode == 1 and b"lane A" in result.stderr:
            return {"released": False}
        require(result.returncode == 0, "invalid-release-probe")
        return {"released": True}

    def overflow(self, engine):
        term = self.terminals[engine]
        require(engine not in self.attempts and engine not in self.trains and not term.turn)
        signal = self.root / ("arm-" + engine)
        trace = self.root / uuid.uuid4().hex
        count = 16384
        trace.touch()
        selected = self.reader(engine)
        temp = signal.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(engine=engine, action="overflow", trace=trace.name, count=count,
                                        **selected)))
        temp.replace(signal)
        size = 0
        try:
            term.burst(count)
            end = time.monotonic() + 10
            while time.monotonic() < end:
                size = max((int(v) for _, field, v in map(str.split, trace.read_text().splitlines())
                            if field == "burst"), default=0)
                if size:
                    break
                time.sleep(.05)
        finally:
            signal.unlink()
        return dict(success=size > 2*1024*1024, count=len(term.chunks), bytes=size,
                    reader=selected.get("reader") if size else None)

    def stopProbe(self, engine):
        term = self.terminals[engine]
        require(term.spawned and not term.closing.is_set() and engine not in self.attempts)
        term.close()
        self.run([sys.executable, "-IB", str(HERE / "spawn.py"), "halt", engine, term.alias])
        term.stopped_at = term.path.stat().st_size
        return dict(stopped=True, eligible=True)

    def stopStatus(self, engine):
        term = self.terminals[engine]
        require(hasattr(term, "stopped_at"))
        job = self.run([sys.executable, "-IB", str(HERE / "spawn.py"), "running", engine])
        with term.path.open("rb") as rows:
            require(term.path.stat().st_size >= term.stopped_at)
            rows.seek(term.stopped_at)
            entered = sum(json.loads(line).get("type") == "user" and term.marker[:-1].encode() in line
                          for line in rows)
        calls = (self.root / "jobs/calls.log").read_text().splitlines()
        resumes = sum(json.loads(line)["argv"] == ["--bg", "--resume", engine] for line in calls)
        return dict(**json.loads(job.stdout), entered=entered, resumes=resumes)

    def idleExit(self, engine):
        term = self.terminals[engine]
        require(term.spawned and self.endpoint == "standin" and engine not in self.attempts)
        term.close()
        self.run(["claude", "stop", engine[:8]])
        return {}

    def close(self):
        tasks = [train.close for train in self.trains.values()]
        tasks.extend(attempt.abandon for attempt in self.attempts.values())
        self.trains.clear()
        self.attempts.clear()
        if self.rpc_slot:
            tasks.append(self.rpc_slot.close)
            self.rpc_slot = None
        if self.daemon:
            tasks.append(lambda: runner.stop(self.daemon, timeout=12, group=True))
        tasks.extend(terminal.close for terminal in self.terminals.values())
        self.terminals.clear()
        if self.temp:
            if hasattr(self, "env"):
                tasks.append(lambda: self.run([sys.executable, "-IB", str(HERE / "spawn.py"), "cleanup"]))
            tasks.append(self.temp.cleanup)
            self.temp = None
        runner.cleanup(*tasks)
        return {}

    def handle(self, msg):
        op = msg.pop("op")
        if op in ("rpcPlan", "rpcArm", "rpcBusy", "rpcHeld", "rpcInvoke", "rpcFinish"):
            import rpc_controls
            return rpc_controls.handle(self, op, msg)
        if op in ("status", "release", "finish"):
            return self.observe(op, **msg)
        if op == "update":
            t = self.terminals[msg["engine"]]
            attempt = self.attempts.get(t.engine)
            if attempt and attempt.selection["action"] == "subscribe":
                attempt.local("receive", {})
            t.update()
            return {}
        require(op in ("start", "reconnected", "close", "arm", "terminal", "request", "member", "stream", "peer",
                       "chunk", "endStream", "armStream", "emit", "finishStream", "delay", "releaseProbe", "idleExit", "spawnOn", "rpcSetupHalt",
                       "child", "overflow", "stopProbe", "stopStatus"))
        return getattr(self, op)(**msg)


def main():
    runner.install_shutdown()
    p = Producer()
    try:
        for line in sys.stdin:
            ident = None
            stop = False
            try:
                msg = json.loads(line)
                require(isinstance(msg, dict) and type(msg.get("id")) is int)
                ident = msg.pop("id")
                stop = msg.get("op") == "close"
                result = dict(ok=True, **p.handle(msg))
            except Invalid as exc:
                result = dict(ok=False, error=str(exc))
            except (ValueError, TypeError, KeyError):
                result = dict(ok=False, error="invalid-request")
            except Exception:
                result = dict(ok=False, error="producer-failed")
            print(json.dumps(dict(id=ident, **result)), flush=True)
            if stop:
                break
    finally:
        p.close()


if __name__ == "__main__":
    main()
