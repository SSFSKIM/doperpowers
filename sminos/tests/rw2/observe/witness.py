"""Out-of-band observations; never send a control or a mark on the measured socket."""
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

ROOT = Path(os.environ["RW2_ROOT"])


def uplink(u):
    # Observe the socket this generation actually dialled, not a later reading
    # of rl10.json after a restart. Fail closed on a changed scratch binding.
    dial = u.rl10.Connection.dial
    send = u.SocketLane.send
    serve = u.serve_link

    def serving(link, stream, ended, woken):
        stream.conn.provider = link.feed is not None and link.feed.mode == "provider"
        return serve(link, stream, ended, woken)

    u.serve_link = serving
    socket_path = Path(os.environ["RW2_SOCKET"])

    def connect(where, *args, **kwargs):
        if Path(where).resolve() != socket_path:
            raise OSError("not the fixture socket")
        version = os.stat(os.environ["SMINOS_RL10"]).st_mtime_ns
        conn = dial(where, *args, **kwargs)
        conn.rw_version = version
        return conn

    def enqueue(lane, frames, then=None):
        snapshots = []
        for frame in frames:
            if frame["t"] == "session":
                msg = frame["message"]
                if msg["kind"] == "rows":
                    sel = active(msg["session"], "rows")
                    if sel and msg["body"]["rows"]:
                        mark(sel, "snapshot")
                if msg["kind"] == "snapshot":
                    sel = live.get(msg["sub"])
                    mark(sel, "snapshot")
                    snapshots.append(sel)
                elif msg["kind"] == "chunk":
                    sel = active(msg["session"])
                    if sel and sel["action"] == "overflow":
                        size = len(json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode())
                        overflow(sel, msg["sub"], msg["body"], size)
                    elif sel and sel["action"] == "stream":
                        marker(sel, msg["body"], lane.conn.provider)
                elif msg["kind"] == "row":
                    sel = active(msg["session"], "subscribe")
                    if sel and msg["body"]["row"].get("message", {}).get("content") == [{"type": "text", "text": sel["next"]}]:
                        if lane.conn.provider:
                            mark(sel, "provider")
                        mark(sel, "snapshot")
                elif msg["kind"] == "raised":
                    sel = active(msg["session"], "request")
                    if lane.conn.provider:
                        mark(sel, "provider")
                    mark(sel, "snapshot")

        if any(f["t"] == "restated" for f in frames):
            def ready():
                with (ROOT / "ready").open("a") as file:
                    print(lane.conn.rw_version, file=file)
                if then:
                    then()
            return send(lane, frames, ready)
        result = send(lane, frames, then)
        for sel in snapshots:
            mark(sel, "emit")
        return result

    u.rl10.Connection.dial = staticmethod(connect)
    u.SocketLane.send = enqueue
    stages(u)


def bridge(b):
    if "RW2_SOCKET" in os.environ:
        return
    # One request per connection. Count actual HTTP framing and bodies, not
    # just JSON. Exclude the synthetic mod's event posts and decision polls.
    setup = b._Handler.setup
    parse = b._Handler.parse_request
    decide = b.Bridge.decide

    def counting(h):
        setup(h)
        h.external = False
        h.incoming = 0
        for method in ("read", "readline"):
            original = getattr(h.rfile, method)

            def count(*args, _read=original, **kwargs):
                data = _read(*args, **kwargs)
                if h.external:
                    mark(active(h.server.bridge.session), "wire", len(data))
                else:
                    h.incoming += len(data)
                return data

            setattr(h.rfile, method, count)
        write = h.wfile.write

        def output(data):
            if not h.external:
                return write(data)
            sel = active(h.server.bridge.session)
            kind = None
            if h.path == "/events" and data.startswith(b"{"):
                kind = json.loads(data).get("type")
            view = sel and sel["action"] == "subscribe" and kind == "snapshot"
            if view:
                mark(sel, "firstSnapshot")
                gate(sel)
            n = write(data)
            mark(sel, "wire", n)
            if sel and sel["action"] == "overflow" and kind == "chunk":
                overflow(sel, id(h), json.loads(data), n)
            if sel and sel["action"] == "stream" and kind == "chunk":
                marker(sel, json.loads(data), False)
            if view or (sel and sel["action"] == "request" and kind == "raised") or (
                    sel and sel["action"] == "subscribe" and kind == "row-seen"):
                mark(sel, "snapshot")
            return n

        h.wfile.write = output

    def request(h):
        ok = parse(h)
        if ok and not (h.command == "POST" and h.path == "/events" or "/wait?" in h.path):
            h.external = True
            sel = active(h.server.bridge.session)
            if sel and ((h.path == "/events" and sel["action"] == "subscribe")
                        or (h.path.startswith("/command") and sel["action"] in ("send", "steer", "interrupt"))
                        or (h.path.endswith("/decision") and sel["action"] == "decide")):
                mark(sel, "receive")
            if sel and sel["action"] == "audit" and h.path.startswith("/command"):
                mark(sel, "inflight")
            mark(sel, "wire", h.incoming)
        return ok

    def decision(bridge, rid, body):
        code, answer = decide(bridge, rid, body)
        if code == 200:
            mark(active(bridge.session, "decide"), "admit")
        return code, answer

    b._Handler.setup = counting
    b._Handler.parse_request = request
    b.Bridge.decide = decision


def active(engine, action=None):
    if not isinstance(engine, str) or not re.fullmatch("[a-f0-9-]{36}", engine):
        return None
    try:
        selection = json.loads((ROOT / ("arm-" + engine)).read_bytes())
    except FileNotFoundError:
        return None
    if selection["engine"] == engine and (not action or action == selection["action"]):
        return selection
    return None


def mark(selection, stage, size=0, at=None):
    if selection:
        stamp = at if at is not None else time.monotonic_ns()
        with (ROOT / selection["trace"]).open("a") as file:
            print(stamp, stage, size, file=file)


bursts = {}


def overflow(sel, sub, body, size):
    key = (sel["trace"], sub)
    count, total = bursts.get(key, (0, 0))
    if body.get("chunkIndex") != count:
        return
    if count + 1 == sel["count"]:
        mark(sel, "burst", total + size)
        bursts.pop(key, None)
    else:
        bursts[key] = (count + 1, total + size)


def marker(sel, body, provider):
    i = body.get("chunkIndex")
    if sel and i in sel["markers"] and body["chunk"].get("text") == f"{sel['ordinal']:08d}{i:08d}":
        if provider:
            mark(sel, "provider", i)
        mark(sel, "snapshot", i)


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


# Keys are private subscription ids. A child and its parent can have
# simultaneous readers; bind the response to the request seen at intake.
live = {}
sessions = {}


def target(frame):
    if frame.get("t") == "subscribe":
        sel = active(frame.get("session"), "subscribe")
        if sel and frame.get("agentId") == sel.get("agent"):
            return sel
    if frame.get("t") == "rows":
        return active(sessions.get(frame.get("sub")), "rows")
    if frame.get("t") == "rpc":
        rpc = frame["rpc"]
        sid = rpc["args"].get("session")
        return active(sid, rpc["rpc"]) or active(sid, "audit")


def stages(u):
    read = u.rl10.Connection.read_line
    dispatch = u.Link.dispatch
    init = u.plane.BridgeReader.__init__
    stream = u.plane.BridgeReader.stream
    put = u.plane.BridgeReader.put
    ask = u.plane.Subscription.ask
    claim = u.rpc.Ledger.claim
    page = u.plane.Subscription.page

    def received(conn, *args, **kwargs):
        raw = read(conn, *args, **kwargs)
        if raw and threading.current_thread().name == "rl10-reader":
            at = time.monotonic_ns()
            try:
                sel = target(json.loads(raw))
            except (ValueError, KeyError, AttributeError, TypeError):
                return raw  # leave the product's own rejection untouched
            if sel:
                mark(sel, "receive", at=at)
                mark(sel, "socketRead", at=at)
        return raw

    def handler(link, frame, stream):
        sel = target(frame)
        sub = frame.get("sub")
        if frame.get("t") == "subscribe":
            sessions[sub] = frame.get("session")
            live[sub] = sel
        if frame.get("t") == "unsubscribe":
            sessions.pop(sub, None)
            live.pop(sub, None)
        if sel:
            if "dispatch" in sel["delay"]:
                time.sleep(sel["delay"]["dispatch"])
            mark(sel, "dispatch")
            if link.feed is not None and link.feed.mode == "provider":
                mark(sel, "provider")
        try:
            local.reader = sel if frame.get("t") == "subscribe" else None
            return dispatch(link, frame, stream)
        finally:
            local.reader = None

    local = threading.local()

    def created(reader, *args, **kwargs):
        init(reader, *args, **kwargs)
        reader.selection = getattr(local, "reader", None)

    def first(reader, conn, redial_until):
        selection = reader.selection
        connect = conn.connect

        def connected():
            connect()
            mark(selection, "bridgeConnect")

        conn.connect = connected
        return stream(reader, conn, redial_until)

    def deliver(reader, item):
        if item[0] == "line" and item[1].get("type") == "snapshot":
            selection = getattr(reader, "selection", None)
            if selection and "bridge" in selection["delay"]:
                time.sleep(selection["delay"]["bridge"])
            mark(selection, "firstSnapshot")
            gate(selection)
            mark(selection, "queued")
        return put(reader, item)

    def acquire(sub, path, work):
        if sub.n is None:
            sel = live.get(sub.sub)
            mark(sel, "read")

            def measured(t):
                answer = work(t)
                mark(sel, "build")
                return answer

            return ask(sub, path, measured)
        return ask(sub, path, work)

    def older(subscription, before, limit):
        sel = active(subscription.session, "rows")
        if sel:
            key = hashlib.sha256(f"{before}:{limit}".encode()).digest()
            mark(sel, "range", int.from_bytes(key[:8], "big"))
            if subscription.bridged and not subscription.ended:
                mark(sel, "bridged")
        return page(subscription, before, limit)

    def admitted(ledger, op, entry):
        took = claim(ledger, op, entry)
        if took and entry.get("rpc"):
            mark(active(entry["session"], entry["rpc"]), "admit")
        return took

    u.rl10.Connection.read_line = received
    u.Link.dispatch = handler
    u.plane.BridgeReader.__init__ = created
    u.plane.BridgeReader.stream = first
    u.plane.BridgeReader.put = deliver
    u.plane.Subscription.ask = acquire
    u.plane.Subscription.page = older
    u.rpc.Ledger.claim = admitted
