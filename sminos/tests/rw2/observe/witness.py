"""Out-of-band observations; never send a control or a mark on the measured socket."""
import json
import threading
import time
import os
from pathlib import Path

ROOT = Path(os.environ["RW2_ROOT"])


def uplink(u):
    # Observe the socket this generation actually dialled, not a later reading
    # of rl10.json after a restart. Fail closed on a changed scratch binding.
    dial = u.rl10.Connection.dial
    send = u.SocketLane.send
    socket_path = Path(os.environ["RW2_SOCKET"])

    def connect(where, *args, **kwargs):
        if Path(where).resolve() != socket_path:
            raise OSError("not the fixture socket")
        version = os.stat(os.environ["SMINOS_RL10"]).st_mtime_ns
        conn = dial(where, *args, **kwargs)
        conn.rw_version = version
        return conn

    def enqueue(lane, frames, then=None):
        for frame in frames:
            if frame["t"] == "session":
                msg = frame["message"]
                if msg["kind"] == "snapshot":
                    sel = active(msg["session"], "subscribe")
                    mark(sel, "snapshot")
                    mark(sel, "emit")
                elif msg["kind"] == "raised":
                    mark(active(msg["session"], "request"), "snapshot")

        if any(f["t"] == "restated" for f in frames):
            def ready():
                with (ROOT / "ready").open("a") as file:
                    print(lane.conn.rw_version, file=file)
                if then:
                    then()
            return send(lane, frames, ready)
        return send(lane, frames, then)

    u.rl10.Connection.dial = staticmethod(connect)
    u.SocketLane.send = enqueue
    stages(u)


def bridge(b):
    pass


def active(engine, action=None):
    try:
        selection = json.loads((ROOT / "arm").read_bytes())
    except FileNotFoundError:
        return None
    if selection["engine"] == engine and (not action or action == selection["action"]):
        return selection
    return None


def mark(selection, stage, size=0):
    if selection:
        stamp = time.monotonic_ns()
        with (ROOT / selection["trace"]).open("a") as file:
            print(stamp, stage, size, file=file)


def gate(selection):
    if selection and selection["hold"] == "snapshot":
        path = ROOT / (selection["trace"] + ".hold")
        if path.exists():
            mark(selection, "held")
            deadline = time.monotonic() + 18
            while path.exists():
                if time.monotonic() > deadline:
                    mark(selection, "error")
                    raise TimeoutError()
                time.sleep(.005)


def target(frame):
    if frame.get("t") == "subscribe" and not frame.get("agentId"):
        return active(frame.get("session"), "subscribe")
    if frame.get("t") == "rpc":
        rpc = frame["rpc"]
        return active(rpc["args"].get("session"), rpc["rpc"])


def stages(u):
    read = u.rl10.Connection.read_line
    dispatch = u.Link.dispatch
    stream = u.plane.BridgeReader.stream
    put = u.plane.BridgeReader.put
    ask = u.plane.Subscription.ask
    claim = u.rpc.Ledger.claim

    def received(conn, *args, **kwargs):
        raw = read(conn, *args, **kwargs)
        if raw and threading.current_thread().name == "rl10-reader":
            frame = json.loads(raw)
            sel = target(frame)
            if sel:
                mark(sel, "receive")
                mark(sel, "socketRead")
        return raw

    def handler(link, frame, stream):
        sel = target(frame)
        if sel:
            mark(sel, "dispatch")
            if link.feed is not None and link.feed.mode == "provider":
                mark(sel, "provider")
        return dispatch(link, frame, stream)

    def first(reader, conn, redial_until):
        selection = active(Path(reader.path).stem, "subscribe")
        reader.selection = selection
        connect = conn.connect

        def connected():
            connect()
            mark(selection, "bridgeConnect")

        conn.connect = connected
        return stream(reader, conn, redial_until)

    def deliver(reader, item):
        if item[0] == "line" and item[1].get("type") == "snapshot":
            selection = getattr(reader, "selection", None)
            mark(selection, "firstSnapshot")
            gate(selection)
            mark(selection, "queued")
        return put(reader, item)

    def acquire(sub, path, work):
        if sub.n is None:
            sel = active(sub.session, "subscribe")
            mark(sel, "read")

            def measured(t):
                answer = work(t)
                mark(sel, "build")
                return answer

            return ask(sub, path, measured)
        return ask(sub, path, work)

    def admitted(ledger, op, entry):
        took = claim(ledger, op, entry)
        if took and entry.get("rpc"):
            mark(active(entry["session"], entry["rpc"]), "admit")
        return took

    u.rl10.Connection.read_line = received
    u.Link.dispatch = handler
    u.plane.BridgeReader.stream = first
    u.plane.BridgeReader.put = deliver
    u.plane.Subscription.ask = acquire
    u.rpc.Ledger.claim = admitted
