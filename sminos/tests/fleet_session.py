#!/usr/bin/env python3
"""A live session as sminos meets it, for bench_fleet.py: the engine a
stand-in, every sminos part of the session the real one or what it starts.

    fleet_session.py '<config JSON>'

One process per live session, the pid its engine record names (bench_fleet
writes the record, `messagingSocketPath` this process's inbox). It is lean on
purpose (one thread, standard library only, no sminos import): the fleet
holds hundreds of them on the owner's working machine, and what it costs is
the engine's share, reported apart from sminos's.

- **The inbox**: the engine's messaging socket, where a peer's frame lands
  (`sminos.send_frame`). Each frame's arrival is logged with the probe marker
  it carries (FLEET-<hex>), the latency legs' end.
- **The bridge child**: `sminos bridge --session <id>`, spawned as the bridge
  mod spawns it (hooks/mods/bridge.tsx), this process its parent and its mod:
  its hello read, the session's start and a resync posted under the hello's
  nonce (as tests/bridge_standin.py does), a `deliver` command answered
  `submitted` and logged, any other command refused as an unknown op.
- **The Task Board mod** (hooks/mods/tasks.tsx): every TICK s, first the
  status `daemon run` keeps (M5): a stat of `daemon/tasks-status/mark.json`
  and of the session's file, each read only when its stat moved, the file
  taken while the mark is of protocol 1, its epoch the file's and its pass
  at most MARK_FRESH s old; else a stat of `$SMINOS_HOME/tasks/state.json`,
  `sminos task status --session <id> --json` started when it moved since the
  last read that answered (forced once as the files stop being trusted),
  every FORCED-th tick regardless, and once at the start; one read at a
  time, a failure holding the looks for a doubling number of ticks.
- **The bridge mod's heartbeat** (bridge.tsx's HEARTBEAT_MS): a beat every
  BEAT s, which posts a `heartbeat` to the child when the state it carries
  moved (it never does here) or `beat_post` s (the config's; bridge.tsx's
  HEARTBEAT_POST_MS, 25 s, by default; 5, every beat, as before the events
  spec's M8) after the last one posted.
- **The name mod** (hooks/mods/name.tsx): the pending name file read every
  NAME_EVERY s (no process unless one is pending, which the bench never
  writes).

The config: cli (the `sminos` launcher), session, cwd, inbox (socket path),
ctl (socket path), go (a file whose existence starts the session's sminos
parts), delay (seconds after it), env (a JSON file, read at the go, holding
the environment the session's sminos children run in: the machine's
environment is final only once it is built, after this process started),
home ($SMINOS_HOME), log (a JSON-lines file shared by the fleet, each line
one O_APPEND write).

The ctl socket takes one JSON line per connection: `raise` {request} posts a
permission prompt to the bridge child (item 4's prompt leg), `settle`
{request}, `block` (the inbox stops accepting: a sender connects into the
backlog and waits out its own timeout, a hung engine), `unblock`.

It ends on SIGTERM, or when its parent (the bench) is gone, taking its bridge
child and a read in flight with it.
"""

import http.client
import json
import os
import re
import selectors
import signal
import socket
import subprocess
import sys
import time

TICK, FORCED, RUN_TIMEOUT, BACKOFF_MAX = 5.0, 12, 10.0, 60   # tasks.tsx: TICK_MS, FORCED_TICKS, RUN_TIMEOUT_MS
MARK_FRESH = 60.0                                            # tasks.tsx: MARK_FRESH_MS
BEAT = 5.0                                                   # bridge.tsx: HEARTBEAT_MS
NAME_EVERY = 15.0                                            # name.tsx: POLL_MS
GO_EVERY = 0.5
NONCE_HEADER = "X-Bridge-Nonce"
MARKER = re.compile(rb"FLEET-[0-9a-f]{8,32}")


def _count(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def status_ok(v):
    """An answer tasks-model.tsx's statusOf takes (its shape, not its tasks'
    texts): anything else is a failed read, which holds the looks."""
    return (isinstance(v, dict) and v.get("v") == 1 and _count(v.get("seq")) and isinstance(v.get("open"), dict)
            and _count(v["open"].get("count")) and _count(v["open"].get("blocking")) and isinstance(v.get("mine"), list)
            and (v.get("board") is None or isinstance(v.get("board"), dict) and isinstance(v["board"].get("url"), str)))


class _Unix(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("bridge", timeout=10)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


class Session:
    def __init__(self, c):
        self.c = c
        self.sid = c["session"]
        self.parent = os.getppid()
        self.sel = selectors.DefaultSelector()
        self.log_fd = os.open(c["log"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        self.inbox = self.listen(c["inbox"])
        self.sel.register(self.inbox, selectors.EVENT_READ, ("accept", None))
        self.ctl = self.listen(c["ctl"])
        self.sel.register(self.ctl, selectors.EVENT_READ, ("ctl", None))
        self.blocked = False
        self.child = self.nonce = self.sock = None
        self.beat_at = -1e9   # monotonic: the last heartbeat posted
        self.store = os.path.join(c["home"], "tasks", "state.json")
        self.names = os.path.join(c["home"], "names", self.sid + ".json")
        self.ticks = self.failures = self.held_until = 0
        self.answered = None
        self.status_dir = os.path.join(c["home"], "daemon", "tasks-status")
        self.mark = (None, None)   # (its stat, what it said)
        self.file = None           # the stat of the session's file last taken
        self.trusted = False
        self.reading = None       # (proc, stat, started, buffer)
        self.again = None
        self.env = None

    def listen(self, path):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(path)
        s.listen(64)
        s.setblocking(False)
        return s

    def log(self, ev, **kw):
        line = json.dumps({"at": time.time(), "sid": self.sid, "ev": ev, **kw}) + "\n"
        os.write(self.log_fd, line.encode())

    # ---------------------------------------------------------- the bridge child

    def start_bridge(self):
        t0 = time.time()
        try:
            self.child = subprocess.Popen([self.c["cli"], "bridge", "--session", self.sid], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=self.c["cwd"],
                                          env=dict(self.env, FLEET_ROLE="bridges"))
            hello = json.loads(self.child.stdout.readline() or b"{}")
        except (OSError, ValueError) as e:
            self.log("bridge", ok=False, error=repr(e))
            return
        if hello.get("op") != "hello":
            self.log("bridge", ok=False, error="no hello: %r" % hello)
            return
        self.sock, self.nonce = hello["socket"], hello["nonce"]
        caps = {"sminos": "fleet", "protocol": 2, "engine": "fleet", "ops": ["deliver"], "reads": [], "routes": {},
                "controls": {"deliver": {"available": True}}}
        ok = self.post({"type": "session", "phase": "start", "session": self.sid, "cwd": self.c["cwd"], "t": 0},
                       {"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": hello.get("seed") or {},
                        "capabilities": caps, "t": 0})
        os.set_blocking(self.child.stdout.fileno(), False)
        self.sel.register(self.child.stdout, selectors.EVENT_READ, ("child", bytearray()))
        self.log("bridge", ok=ok, took=time.time() - t0, child=self.child.pid)

    def post(self, *events):
        c = _Unix(self.sock)
        try:
            c.request("POST", "/events", body=json.dumps(list(events)).encode(),
                      headers={"content-type": "application/json", NONCE_HEADER: self.nonce})
            return c.getresponse().status == 204
        except OSError:
            return False
        finally:
            c.close()

    def command(self, line):
        try:
            cmd = json.loads(line)
        except ValueError:
            return
        op, oid = cmd.get("op"), cmd.get("id")
        if op == "deliver":
            m = MARKER.search(str(cmd.get("text") or "").encode())
            self.log("deliver", marker=m.group().decode() if m else None)
            self.post({"type": "delivered", "key": cmd.get("key"), "outcome": "submitted", "t": 0},
                      {"type": "result", "id": oid, "op": op, "ok": True, "result": {"submitted": True}})
        elif oid is not None:
            self.post({"type": "result", "id": oid, "op": op, "ok": False, "error": "unknown op: %s" % op})

    # ---------------------------------------------------------- the Task Board mod

    def stat(self):
        try:
            s = os.stat(self.store)
            return "file:%d:%d" % (s.st_size, s.st_mtime_ns)
        except OSError:
            return "absent"

    @staticmethod
    def key(path):
        try:
            s = os.stat(path)
            return (s.st_ino, s.st_size, s.st_mtime_ns)
        except OSError:
            return None

    def from_files(self):
        """tasks.tsx's fromFiles: whether the producer's file is the answer (no process)."""
        mk = self.key(os.path.join(self.status_dir, "mark.json"))
        if mk is None:
            return False
        if self.mark[0] != mk:
            try:
                with open(os.path.join(self.status_dir, "mark.json")) as f:
                    self.mark = (mk, json.load(f))
            except (OSError, ValueError):
                self.mark = (mk, {})
        m = self.mark[1] if isinstance(self.mark[1], dict) else {}
        if m.get("v") != 1 or not isinstance(m.get("pass"), (int, float)) or time.time() * 1000 - m["pass"] > MARK_FRESH * 1000:
            return False
        path = os.path.join(self.status_dir, self.sid + ".json")
        fk = self.key(path)
        if fk is None:
            return False
        if self.trusted and fk == self.file:
            return True
        try:
            with open(path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return False
        if d.get("v") != 1 or d.get("epoch") != m.get("epoch") or d.get("session") != self.sid or not status_ok(d.get("status")):
            return False
        self.file, self.trusted = fk, True
        self.log("task-file")
        return True

    def look(self, forced=False):
        if self.reading is not None:
            self.again = forced or bool(self.again)
            return
        if self.from_files():
            return
        if self.trusted:
            self.trusted, self.answered, self.held_until, forced = False, None, 0, True
        if self.ticks < self.held_until:
            return
        stat = self.stat()
        if not forced and self.answered == stat:
            return
        try:
            proc = subprocess.Popen([self.c["cli"], "task", "status", "--session", self.sid, "--json"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    cwd=self.c["cwd"], env=dict(self.env, FLEET_ROLE="mods"))
        except OSError as e:
            self.failed(repr(e))
            return
        os.set_blocking(proc.stdout.fileno(), False)
        self.reading = (proc, stat, time.monotonic(), bytearray())
        self.sel.register(proc.stdout, selectors.EVENT_READ, ("task", None))

    def read_done(self, timed_out=False):
        proc, stat, started, buf = self.reading
        self.sel.unregister(proc.stdout)
        proc.stdout.close()
        if timed_out:
            proc.kill()
        _, status, ru = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        self.reading = None
        ok = proc.returncode == 0 and not timed_out
        if ok:
            try:
                ok = status_ok(json.loads(bytes(buf)))
            except ValueError:
                ok = False
        self.log("task", ok=ok, exit=proc.returncode, wall=time.monotonic() - started, cpu=ru.ru_utime + ru.ru_stime)
        if ok:
            self.failures = 0
            self.answered = stat
        else:
            self.failed("exit %s" % proc.returncode)
        if self.again is not None:
            forced, self.again = self.again, None
            self.look(forced)

    def failed(self, why):
        self.failures += 1
        self.held_until = self.ticks + min(2 ** (self.failures - 1), BACKOFF_MAX)

    def tick(self):
        self.ticks += 1
        self.look(self.ticks % FORCED == 0)

    def name_look(self):
        try:
            with open(self.names) as f:
                f.read()
        except OSError:
            pass

    # ---------------------------------------------------------- the loop

    def on_ctl(self, conn):
        conn.settimeout(2)
        try:
            data = conn.recv(65536)
            req = json.loads(data.decode() or "{}")
            op = req.get("op")
            if op == "raise" and self.nonce:
                ok = self.post({"type": "raised", "request": req["request"], "tool": "Bash",
                                "input": {"command": "echo %s" % req.get("marker", req["request"])}, "agentId": None,
                                "t": int(time.time() * 1000)})
            elif op == "settle" and self.nonce:
                ok = self.post({"type": "settled", "request": req["request"], "winner": "terminal",
                                "outcome": "allow", "by": "terminal", "t": int(time.time() * 1000)})
            elif op == "seen" and self.nonce:
                # The mod's row-seen notice for a row the engine took (bridge.tsx): a desk subscription draws a
                # noticed row at once, and an unnoticed one only after the plane's UNNAMED_WAIT.
                ok = self.post({"type": "row-seen", "uuid": req["uuid"], "agentId": None, "door": "append",
                                "t": int(time.time() * 1000)})
            elif op in ("block", "unblock"):
                self.blocked = op == "block"
                if self.blocked:
                    self.sel.unregister(self.inbox)
                else:
                    self.sel.register(self.inbox, selectors.EVENT_READ, ("accept", None))
                ok = True
            else:
                ok = False
            conn.sendall(json.dumps({"ok": ok}).encode())
        except (OSError, ValueError, KeyError):
            pass
        finally:
            conn.close()

    def run(self):
        go_at = None
        due = {"go": time.monotonic()}
        while True:
            now = time.monotonic()
            if os.getppid() != self.parent:
                return
            for what in [k for k, t in due.items() if t <= now]:
                if what == "go":
                    if go_at is None and os.path.exists(self.c["go"]):
                        go_at = now
                    if go_at is not None and now - go_at >= self.c.get("delay", 0):
                        del due["go"]
                        with open(self.c["env"]) as f:
                            self.env = json.load(f)
                        self.start_bridge()
                        self.look()   # the session's start (registerTasks)
                        due.update(tick=now + TICK, name=now + NAME_EVERY, beat=now + BEAT)
                    else:
                        due["go"] = now + (GO_EVERY if go_at is None else max(0.0, go_at + self.c["delay"] - now))
                elif what == "tick":
                    due["tick"] += TICK
                    self.tick()
                elif what == "name":
                    due["name"] += NAME_EVERY
                    self.name_look()
                elif what == "beat":
                    due["beat"] += BEAT
                    if self.nonce and now - self.beat_at >= float(self.c.get("beat_post", 25.0)) - 0.01:
                        self.beat_at = now
                        self.post({"type": "heartbeat", "state": {"mainTurn": None, "isStreaming": False, "tools": []},
                                   "t": int(time.time() * 1000)})
            if self.reading is not None and now - self.reading[2] > RUN_TIMEOUT:
                self.read_done(timed_out=True)
            wait = min(due.values()) - time.monotonic()
            if self.reading is not None:
                wait = min(wait, self.reading[2] + RUN_TIMEOUT - time.monotonic())
            for key, _ in self.sel.select(max(0.0, min(wait, TICK))):
                kind, buf = key.data
                if kind == "accept":
                    try:
                        conn, _ = self.inbox.accept()
                    except OSError:
                        continue
                    conn.setblocking(False)
                    self.sel.register(conn, selectors.EVENT_READ, ("frame", bytearray()))
                elif kind == "frame":
                    try:
                        chunk = key.fileobj.recv(1 << 16)
                    except BlockingIOError:
                        continue
                    except OSError:
                        chunk = b""
                    if chunk:
                        buf += chunk
                        continue
                    self.sel.unregister(key.fileobj)
                    key.fileobj.close()
                    m = MARKER.search(bytes(buf))
                    self.log("inbox", marker=m.group().decode() if m else None, bytes=len(buf))
                elif kind == "ctl":
                    try:
                        conn, _ = self.ctl.accept()
                    except OSError:
                        continue
                    conn.setblocking(True)
                    self.on_ctl(conn)
                elif kind == "child":
                    try:
                        chunk = os.read(key.fileobj.fileno(), 1 << 16)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        self.sel.unregister(key.fileobj)
                        self.log("bridge-gone")
                        continue
                    buf += chunk
                    while b"\n" in buf:
                        i = buf.index(b"\n")
                        line = bytes(buf[:i])
                        del buf[:i + 1]
                        self.command(line)
                elif kind == "task":
                    proc, _, _, out = self.reading
                    try:
                        chunk = os.read(proc.stdout.fileno(), 1 << 16)
                    except BlockingIOError:
                        continue
                    if chunk:
                        out += chunk
                    else:
                        self.read_done()

    def close(self):
        for p in (self.child, self.reading[0] if self.reading else None):
            if p is not None and p.poll() is None:
                p.terminate()
        for p in (self.child, self.reading[0] if self.reading else None):
            if p is not None:
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
        for path in (self.c["inbox"], self.c["ctl"]):
            try:
                os.unlink(path)
            except OSError:
                pass


def main():
    c = json.loads(sys.argv[1])
    s = Session(c)

    def on_term(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, on_term)
    try:
        s.run()
    except (SystemExit, KeyboardInterrupt):
        pass
    finally:
        s.close()


if __name__ == "__main__":
    main()
