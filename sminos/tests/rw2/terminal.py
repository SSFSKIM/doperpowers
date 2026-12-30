"""RW2's terminal source: real sminos bridge child, synthetic engine and mod.

The scene supplies the isolated home, session membership and config registration.
Each stand-in uses its own bridge child's live PID for the engine presence record.
Effects are witnessed here, not inferred from subscription, ACK or RPC outcome.
"""
import contextlib
import datetime
import http.client
import json
from pathlib import Path
import re
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
import uuid

from contract import record

PLUGIN = Path(__file__).resolve().parents[2]
CLI = PLUGIN / "skills/sminos/scripts/sminos_cli.py"
CAPS = {"sminos": json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())["version"],
        "protocol": 2, "engine": "mod-standin", "ops": ["deliver", "steer", "interrupt", "ping", "read"],
        "reads": ["status"], "routes": {}, "controls": {"decide": {"available": True}, "interrupt.turn": {"available": True}}}


class Terminal:
    def __init__(self, env, cwd, engine, ordinal, size, observe):
        home = Path(env["HOME"])
        self.config = Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude")
        root = Path(env["SMINOS_HOME"])
        if not all(p.is_absolute() for p in (home, root, self.config)) or str(uuid.UUID(engine)) != engine:
            raise ValueError("invalid-terminal-binding")
        self.env, self.cwd, self.engine = env, str(cwd), engine
        self.ordinal, self.observe = ordinal, observe
        self.count = {"small": 32, "long": 32768}[size]
        self.older = {}
        self.launch = secrets.token_urlsafe(16)
        self.sock = str(root / "bridge" / (engine + ".sock"))
        self.path = self.config / "projects" / re.sub("[^a-zA-Z0-9]", "-", self.cwd) / (engine + ".jsonl")
        self.last = self.proc = self.turn = self.request_id = None
        self.child_id = None
        self.hold = self.held = None
        self.lock = threading.RLock()
        self.closing = threading.Event()
        self.threads = []
        self.sockets = set()
        self.io_lock = threading.Lock()
        self.cancelled = False
        self.context = threading.local()

    def _row(self, f, role, content):
        uid = str(uuid.uuid4())
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        message = {"role": role, "content": content}
        if role == "assistant":
            message.update(model="mod-standin", id="msg_" + uid, type="message", stop_reason="end_turn")
        row = {"uuid": uid, "parentUuid": self.last, "sessionId": self.engine, "cwd": self.cwd,
               "timestamp": stamp, "type": role, "message": message}
        f.write(json.dumps(row) + "\n")
        self.last = uid
        return uid

    def _presence(self, status):
        if self.spawned:
            return  # The actual background process holds this session and inbox.
        path = self.config / "sessions" / ("%d.json" % self.pid)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid": self.pid, "sessionId": self.engine, "kind": "interactive",
                                   "status": status, "cwd": self.cwd}))
        tmp.replace(path)
        self.presence = path

    def start(self, spawned=False):
        self.spawned = spawned
        if spawned:
            # Same job, project and transcript. Keep the launch turn before the generated window.
            with self.path.open() as f:
                for line in f:
                    self.last = json.loads(line)["uuid"]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a" if spawned else "x") as f:
            for j in range(self.count):
                text = record(self.ordinal, j)
                content = [{"type": "text", "text": text}] if j % 2 else text
                uid = self._row(f, "assistant" if j % 2 else "user", content)
                if 24544 <= j <= 24575:
                    self.older[uid] = content
        # Only the RW2 producer supplies the witness on the child's PYTHONPATH.
        flags = "-B" if self.env.get("RW2_ROOT") else "-IB"
        self.proc = subprocess.Popen([sys.executable, flags, str(CLI), "bridge", "--session", self.engine,
                                      "--launch=" + self.launch], cwd=self.cwd, env=self.env,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        self.pid = self.proc.pid
        try:
            if not select.select([self.proc.stdout], [], [], 15)[0]:
                raise TimeoutError("bridge-hello")
            hello = json.loads(self.proc.stdout.readline())
            if (hello["op"], hello["socket"], hello["launch"], hello["seed"]) != (
                    "hello", self.sock, self.launch, {"main": self.last}):
                raise ValueError("unexpected-bridge")
            self.nonce = hello["nonce"]
            self.delivered = hello["kept"]["delivered"]
            self._presence("idle")
            self._spawn(self._commands)
            if self.hold != "snapshot":
                self._resync()
        except BaseException:
            self.close()
            raise

    def _resync(self):
        # Preserve approvals the bridge already received during a held first sync.
        self._post({"type": "resync", "sessionInfo": {"session": self.engine, "cwd": self.cwd},
                    "cut": {"main": self.last}, "namedBlocks": True, "turns": [], "streaming": [],
                    "agents": [], "capabilities": CAPS})

    def _spawn(self, fn):
        def run():
            try:
                fn()
            except Exception:
                if not self.closing.is_set():
                    self.observe("error", {})

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.threads.append(thread)

    def cancel(self):
        # A pacing worker can hold self.lock over several bridge calls.
        # Interrupt the current call without first waiting for that lock.
        with self.io_lock:
            self.cancelled = True
            for sock in self.sockets:
                with contextlib.suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)

    def close(self):
        if not self.proc or self.closing.is_set():
            return
        self.closing.set()
        self.cancel()
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        for thread in self.threads:
            thread.join()
        self.proc.stdout.close()
        if hasattr(self, "presence"):
            self.presence.unlink(missing_ok=True)

    @contextlib.contextmanager
    def _socket(self):
        with socket.socket(socket.AF_UNIX) as s:
            with self.io_lock:
                if self.cancelled:
                    raise OSError("cancelled")
                self.sockets.add(s)
            try:
                yield s
            finally:
                with self.io_lock:
                    self.sockets.remove(s)

    def _exchange(self, route, events=None):
        with self._socket() as s:
            s.settimeout(10)
            s.connect(self.sock)
            if self.cancelled:
                raise OSError("cancelled")
            c = http.client.HTTPConnection("bridge")
            c.sock = s
            if events is None:
                c.request("GET", route)
            else:
                c.request("POST", route, json.dumps(events), {"X-Bridge-Nonce": self.nonce})
            with c.getresponse() as res:
                data = res.read()
                if res.status == 204:
                    return None
                if events is None and res.status == 200:
                    return json.loads(data)
                raise RuntimeError("bridge-response-%d" % res.status)

    def _post(self, *events):
        self._exchange("/events", [{"t": int(time.time() * 1000), **e} for e in events])

    def arm(self, hold):
        with self.lock:
            if self.hold or hold not in (None, "snapshot", "stream", "reply"):
                raise ValueError("invalid-terminal-hold")
            if hold == "snapshot" and self.proc:
                raise ValueError("already-synced")
            if hold == "stream":
                if self.turn:
                    raise ValueError("already-streaming")
                self.turn = str(uuid.uuid4())
                self.chunks = []
                self._presence("busy")
                self._post({"type": "turn", "phase": "start", "turnId": self.turn, "agentId": None},
                           {"type": "step", "phase": "start", **self._step(), "model": "mod-standin"})
                self.chunk(0)
            else:
                self.hold = hold

    def _step(self):
        return {"turnId": self.turn, "agentId": None, "step": 0}

    def chunk(self, index):
        with self.lock:
            if not self.turn or type(index) is not int or index != len(self.chunks):
                raise ValueError("out-of-order-chunk")
            text = f"{self.ordinal:08d}{index:08d}"
            self._post({"type": "chunk", **self._step(), "chunkIndex": index,
                        "chunk": {"kind": "text", "index": 0, "text": text}})
            self.chunks.append(text)
            self.observe("chunk", {"index": index})

    def burst(self, count):
        with self.lock:
            self.arm("stream")
            for start in range(1, count, 64):
                batch = []
                for i in range(start, min(start+64, count)):
                    text = f"{self.ordinal:08d}{i:08d}"
                    batch.append(dict(type="chunk", **self._step(), chunkIndex=i,
                                      chunk=dict(kind="text", index=0, text=text)))
                    self.chunks.append(text)
                self._post(*batch)
                time.sleep(.005)  # let the bridge and plane drain their queues
            self.end_stream()

    def end_stream(self):
        with self.lock:
            if not self.turn:
                raise ValueError("not-streaming")
            with self.path.open("a") as f:
                uid = self._row(f, "assistant", [{"type": "text", "text": "".join(self.chunks)}])
            self._post({"type": "block-row", **self._step(), "index": 0, "uuid": uid},
                       {"type": "step", "phase": "end", **self._step(), "stopReason": "end_turn", "usage": None},
                       {"type": "turn", "phase": "complete", "turnId": self.turn, "agentId": None,
                        "reason": "completed", "usage": None})
            self.turn = None
            self._presence("idle")

    def release(self, abandon=False):
        with self.lock:
            hold, reply = self.hold, self.held
            self.hold = self.held = None
            if not abandon:
                if hold == "snapshot":
                    self._resync()
                elif reply:
                    self._post(reply)

    def child(self):
        with self.lock:
            if self.child_id:
                raise ValueError("child-already-created")
            agent = self.child_id = "a" + uuid.uuid4().hex[:16]
            folder = self.path.with_suffix("") / "subagents"
            folder.mkdir(parents=True, exist_ok=True)
            base = folder / ("agent-" + agent)
            info = dict(agentId=agent, parentAgentId=None, subagentType="general-purpose",
                        description="Generated child", background=True, toolUseId="toolu_" + agent)
            base.with_suffix(".meta.json").write_text(json.dumps(info))
            self._post(dict(type="agent", phase="spawn", **info))
            previous = None
            with base.with_suffix(".jsonl").open("x") as f:
                for j in range(4):
                    uid = str(uuid.uuid4())
                    row = dict(uuid=uid, parentUuid=previous, agentId=agent, sessionId=self.engine,
                               isSidechain=True, cwd=self.cwd, type="user",
                               message=dict(role="user", content=record(self.ordinal, j)))
                    print(json.dumps(row), file=f)
                    previous = uid
            self._post(dict(type="row-seen", agentId=agent, uuid=previous, door="append"))
            return agent

    def update(self):
        with self.lock:
            text = record(self.ordinal, self.count)
            with self.path.open("a") as f:
                uid = self._row(f, "assistant", [{"type": "text", "text": text}])
            self.count += 1
            if self.env.get("RW2_ROOT"):
                self.observe("position", {"uuid": uid})
            self._post({"type": "row-seen", "uuid": uid, "door": "append", "agentId": None})
            self.observe("update", {})

    def request(self):
        with self.lock:
            if self.request_id:
                raise ValueError("request-pending")
            rid = self.request_id = "toolu_" + uuid.uuid4().hex
            if self.env.get("RW2_ROOT"):
                self.observe("request", {"id": rid})
            self._presence("waiting")
            self._post({"type": "raised", "request": rid, "tool": "Bash", "agentId": None,
                        "input": {"command": record(self.ordinal, 0)}})
            self.observe("raised", {})
            self._spawn(lambda: self._decision(rid))
            return rid

    def _decision(self, rid):
        while not self.closing.is_set():
            answer = self._exchange("/requests/%s/wait?ms=5000" % rid)
            if answer:
                with self.lock:
                    by = answer["by"]
                    # This is the mod taking the winning decision, before its
                    # settlement can be consumed on another connection.
                    self.context.request, self.context.answer = rid, answer
                    self.observe("answered", {})
                    self._post({"type": "settled", "request": rid, "winner": "other" if by == "cli" else "web",
                                "outcome": answer["decision"]["behavior"], "by": by})
                    self.request_id = None
                    self._presence("busy" if self.turn else "idle")
                return

    def _commands(self):
        for line in self.proc.stdout:
            with self.lock:
                self.context.command = json.loads(line)
                try:
                    self._command(self.context.command)
                finally:
                    self.context.command = None
        if not self.closing.is_set():
            self.observe("error", {})

    def _command(self, cmd):
        op = cmd["op"]
        reply = {"type": "result", "id": cmd["id"], "op": op, "ok": True}
        if op == "ping":
            data = {"pong": True, "state": {"mainTurn": self.turn, "isStreaming": bool(self.turn), "tools": []}}
        elif op == "read" and cmd.get("what") == "status":
            data = {"model": "mod-standin", "cwd": self.cwd, "root": self.cwd, "repo": None,
                    "surfaces": ["terminal"], "override": None, "version": {"version": "mod-standin"}}
        elif op == "interrupt" and "turn" in cmd and cmd["turn"] != self.turn:   # as bridge.tsx's, which offers `interrupt.turn`
            return self._post({**reply, "ok": False, "code": "turn-ended", "error": "that turn is not running: nothing was interrupted"})
        elif op == "interrupt":
            data = {"turnId": self.turn, "stopped": [], "running": []}
            if self.turn:
                self.observe("admitted", {})
                self._post({"type": "turn", "phase": "complete", "turnId": self.turn,
                            "agentId": None, "reason": "aborted"})
                self.turn = None
                self._presence("idle")
                self.observe("interrupted", {})
        elif op == "steer" and not self.turn:
            return self._post({**reply, "ok": False, "error": "no turn is running to steer: send it instead"})
        elif op in ("deliver", "steer") and cmd.get("text") in (self.marker, self.marker[:-1]):
            return self._entry(cmd, reply)
        else:
            return self._post({**reply, "ok": False, "error": "unsupported fixture command or wrong marker"})
        self._post({**reply, "result": data})

    @property
    def marker(self):
        return record(self.ordinal, 0)

    def _entry(self, cmd, reply):
        steer = cmd["op"] == "steer"
        text = cmd["text"]
        if not steer:
            key = cmd.get("key")
            writer = key.get("writer") if isinstance(key, dict) else None
            if (not isinstance(writer, str) or not writer or "project" in key or type(key.get("seq")) is not int
                    or re.fullmatch(r".*/[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", writer)):
                return self._post({**reply, "ok": False, "error": "not an owner delivery"})
            seq = key["seq"]
            if seq <= self.delivered.get(writer, 0):
                return self._post({"type": "delivered", "key": key, "outcome": "duplicate"},
                                  {**reply, "result": {"duplicate": True}})
            self.delivered[writer] = seq
        self.observe("admitted", {})
        hold = self.hold == "reply" and not self.held
        if not steer:
            reply["result"] = {"submitted": True}
            self._post({"type": "delivered", "key": key, "outcome": "submitted"}, *([] if hold else [reply]))
        content = [{"type": "text", "text": "[sminos steer from human]\n" + text}] if steer else text
        with self.path.open("a") as f:
            uid = self._row(f, "user", content)
        self.observe("entered", {"action": "steer" if steer else "send", "normalized": text != self.marker})
        events = [{"type": "row-seen", "uuid": uid, "door": "note" if steer else "append", "agentId": None}]
        if steer:
            reply["result"] = {"row": uid}
            if not hold:
                events.append(reply)
        else:
            events.append({"type": "delivered", "key": key, "outcome": "entered", "uuid": uid})
        self._post(*events)
        if hold:
            self.held = reply
            self.observe("held", {})
