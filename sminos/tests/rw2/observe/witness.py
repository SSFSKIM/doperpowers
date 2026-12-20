"""Out-of-band observations; never send a control or mark on the measured socket."""
import collections
import json
import os
from pathlib import Path
import sys
import threading
import time
import uuid

import proof

ROOT = Path(os.environ["RW2_ROOT"])
completion = threading.local()


def mark(sel, stage, value=0, at=None):
    proof.mark(ROOT, sel, stage, value, at if at is not None else getattr(completion, "at", None))


def active(engine, action=None):
    return proof.select(ROOT, engine, action)


def uplink(u):
    dial = u.rl10.Connection.dial
    handshake = u.rl10.Connection.handshake
    serve = u.serve_link
    send = u.SocketLane.send
    init_lane = u.SocketLane.__init__

    def init(lane, conn, put, ended):
        def posted(item):
            if item[0] == "sent":
                # The callback runs later on the main loop. The writer
                # itself timestamps the completed batch before handing it off.
                at = time.monotonic_ns()
                for fn in item[1]:
                    if hasattr(fn, "rw_done"):
                        fn.rw_done = at
            return put(item)
        init_lane(lane, conn, posted, ended)

    if Path(u.rpc.SMINOS_PEER_CLI[-1]).name != "sminos_peer.py":
        raise RuntimeError("unexpected peer launcher")
    u.rpc.SMINOS_PEER_CLI = [sys.executable, "-IB", str(Path(__file__).resolve().parents[1] / "peer_launch.py")]

    def connect(where, *args, **kwargs):
        socket_path = Path(os.environ["RW2_SOCKET"])
        descriptor = Path(os.environ["SMINOS_RL10"])
        if Path(where).resolve() != socket_path or descriptor.resolve() != descriptor:
            raise OSError("not the fixture socket")
        version = descriptor.stat().st_mtime_ns
        conn = dial(where, *args, **kwargs)
        try:
            data = proof.load(descriptor)
            if (not data or version != descriptor.stat().st_mtime_ns or proof.peer_pid(conn.sock) != data["pid"]
                    or Path(data["socket"]).resolve() != socket_path):
                raise OSError("endpoint replaced")
            conn.source = dict(version=version, pid=data["pid"], build=data["build"], connection=uuid.uuid4().hex)
            conn.subs, conn.queue = {}, collections.defaultdict(collections.deque)
            return conn
        except BaseException:
            conn.close()
            raise

    def checked(conn, *args, **kwargs):
        welcome = handshake(conn, *args, **kwargs)
        if welcome.get("build") != conn.source["build"]:
            raise OSError("wrong endpoint welcome")
        return welcome

    def serving(link, stream, ended, woken):
        stream.conn.provider = link.feed is not None and link.feed.mode == "provider"
        try:
            return serve(link, stream, ended, woken)
        finally:
            if proof.connection(ROOT) == stream.conn.source["connection"]:
                (ROOT / "connected").unlink(missing_ok=True)

    def enqueue(lane, frames, then=None):
        # Bind before enqueue. A normal return, including a closed lane,
        # cannot publish a success. Only the production writer can do that.
        callbacks = []
        for frame in frames:
            prepare(lane.conn, frame, callbacks)

        # Drain only writes before collection, not a future action.
        if callbacks:
            path = ROOT / ("write-" + lane.conn.source["connection"] + "-" + uuid.uuid4().hex)
            path.touch()

        def completed():
            completion.at = completed.rw_done
            try:
                for callback in callbacks:
                    callback()
            finally:
                completion.at = None
                path.unlink(missing_ok=True)
                if then:
                    then()

        completed.rw_done = None
        return send(lane, frames, completed if callbacks else then)

    u.rl10.Connection.dial = staticmethod(connect)
    u.rl10.Connection.handshake = checked
    u.serve_link = serving
    u.SocketLane.__init__ = init
    u.SocketLane.send = enqueue
    stages(u)
    import rpc_watch
    rpc_watch.install(u, ROOT)


def publication(conn, frame):
    path = ROOT / ("member-" + frame["session"])
    if frame.get("gone"):
        path.unlink(missing_ok=True)
    else:
        path.write_text(conn.source["connection"])


def readers(conn, engine):
    main = [key for key, state in conn.subs.items()
            if state["engine"] == engine and not state["agent"] and state["ready"]]
    proof.write(ROOT / ("readers-" + engine), dict(main=main, connection=conn.source["connection"]))


def has_position(sel, rows):
    if not sel.get("continuity"):
        return True
    expected = proof.load(ROOT / (sel["trace"] + ".position"))
    return bool(expected and any(row.get("uuid") == expected and
                                 row.get("message", {}).get("content") == [{"type": "text", "text": sel["next"]}]
                                 for row in rows))


def output(sel, provider, reader=None):
    if reader is not None and not proof.reserve(ROOT, sel, "reader-" + sel.get("source", "local"), reader):
        return
    if provider:
        mark(sel, "provider")
    mark(sel, "snapshot")
    mark(sel, "emit")


def notice(engine, requests):
    sel = active(engine, "request")
    if sel:
        rid = proof.load(ROOT / (sel["trace"] + ".request"))
        if rid and any(r.get("request") == rid and r.get("session", engine) == engine for r in requests):
            return sel


def page_written(sel, reader, sub, body, provider):
    if "older" not in sel:
        return output(sel, provider, sub)
    # Count only completed writes on this subscription in this attempt.
    # A repeated half-page, another sub's rows, or an off-chain copy cannot
    # complete the union. A long gap keeps its earlier synchronization mark.
    if not reader["ready"] or not sel["older"]:
        return
    if sel["continuity"] and proof.load(ROOT / (sel["trace"] + ".reader-" + sel["source"])) != sub:
        return
    if reader.get("window") != sel["trace"]:
        reader.update(window=sel["trace"], covered=set())
    covered = reader["covered"]
    if len(covered) == len(sel["older"]):
        return
    excluded = set(body.get("offChain", ()))
    for row in body["rows"]:
        uid = row["uuid"]
        if (uid in sel["older"] and uid not in excluded and row.get("sessionId") == sel["engine"]
                and row.get("message", {}).get("content") == sel["older"][uid]):
            covered.add(uid)
    if len(covered) == len(sel["older"]):
        mark(sel, "older")
        if not sel["continuity"]:
            output(sel, provider, sub)


def prepare(conn, frame, done):
    kind = frame.get("t")
    source = conn.source["connection"]
    if kind == "restated":
        done.append(lambda: proof.write(ROOT / "connected", conn.source))
    elif kind == "member" and proof.safe(frame.get("session")):
        done.append(lambda: publication(conn, frame))
    elif kind == "pending":
        for item in frame["raised"]:
            sel = notice(item.get("session"), [item])
            if sel:
                done.append(lambda s=sel: output(dict(s, source=source), conn.provider))
    elif kind == "session":
        msg = frame["message"]
        sub, event, engine = msg.get("sub"), msg["kind"], msg.get("session")
        if not proof.safe(engine):
            return
        body = msg["body"]
        if event == "raised":
            sel = notice(engine, [body])
            if sel:
                done.append(lambda: output(dict(sel, source=source), conn.provider))
            return
        reader = conn.subs.get(sub)
        if not reader or reader["engine"] != engine:
            return
        if event == "snapshot":
            def opened():
                if conn.subs.get(sub) is reader:
                    reader["ready"] = True
                    readers(conn, engine)
            done.append(opened)
            sel = reader["arm"]
            if sel and has_position(sel, body["rows"]):
                done.append(lambda: output(sel, conn.provider, sub))
        elif event == "end":
            conn.subs.pop(sub, None)
            readers(conn, engine)
        elif event == "rows":
            pending = reader["pages"].get(body.get("before"))
            sel = pending.popleft() if pending else None
            if sel and body["rows"]:
                done.append(lambda: page_written(sel, reader, sub, body, conn.provider))
        elif event in ("row", "chunk") and not reader["agent"]:
            sel = active(engine)
            if not sel:
                return
            selected = sel.get("reader") == sub and sel.get("connection") == source
            same_arm = sel["trace"] == (reader["arm"] or {}).get("trace")
            if event == "row" and sel.get("continuity") and (selected or same_arm) and has_position(sel, [body["row"]]):
                # Both frames can be queued before the first completion.
                # Evaluate readiness in successful writer order, not here.
                def updated():
                    if reader["ready"]:
                        evidence = dict(sel, source=source)
                        if same_arm:
                            output(evidence, conn.provider, sub)
                        else:
                            mark(evidence, "retained", int(conn.provider))
                done.append(updated)
            if event == "chunk" and selected and reader["ready"]:
                if sel["action"] == "overflow":
                    size = len(json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode())
                    done.append(lambda: overflow(sel, sub, body, size))
                elif sel["action"] == "stream" and body.get("chunkIndex") in sel["markers"]:
                    done.append(lambda: marker(sel, body, conn.provider))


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


def parsed(frame):
    """Only parse enough to observe. Malformed inputs stay production's to reject."""
    if not isinstance(frame, dict):
        return
    kind = frame.get("t")
    if kind == "rpc":
        rpc = frame.get("rpc")
        if not isinstance(rpc, dict) or not isinstance(rpc.get("args"), dict):
            return
        if not proof.safe(rpc["args"].get("session")) or not isinstance(rpc.get("rpc"), str):
            return
        op = rpc.get("opId") or rpc.get("nonce")
        if isinstance(op, str) and op and not rpc.get("peer") and isinstance(rpc.get("nonce"), str):
            return kind, op, rpc["nonce"]
    sub = frame.get("sub")
    if not isinstance(sub, str) or not sub:
        return
    if kind == "subscribe" and proof.safe(frame.get("session")) and isinstance(frame.get("agentId"), (str, type(None))):
        return kind, sub
    if kind == "rows" and isinstance(frame.get("before"), str) and type(frame.get("limit")) is int:
        return kind, sub, frame["before"], frame["limit"]
    if kind == "unsubscribe":
        return kind, sub


def operation(rpc, op):
    args = rpc["args"]
    engine = args["session"]
    # Even unarmed commands consume their ID, across uplink replacement.
    fresh = proof.write(ROOT / ("seen-" + proof.digest(op)), True, once=True)
    sel = active(engine)
    if not sel or sel["action"] == "audit":
        return sel
    if not fresh or rpc["rpc"] != sel["action"] or sel.get("op") not in (None, op):
        return
    context = rpc.get("context")
    if not isinstance(context, dict) or context.get("launch") != sel["launch"] or context.get("session") != engine:
        return
    if rpc["rpc"] in ("send", "steer") and args.get("text") not in (sel["marker"], sel["marker"][:-1]):
        return
    if rpc["rpc"] == "decide" and (not isinstance(args.get("digest"), dict) or
                                    args["digest"].get("request") != sel["request"]):
        return
    if proof.reserve(ROOT, sel, "op", op):
        return sel


def intake(conn, key, frame, at):
    kind, identity = key[:2]
    sel = work = None
    if kind == "rpc":
        work = proof.begin(ROOT, frame["rpc"]["args"]["session"])
        sel = operation(frame["rpc"], identity)
    elif kind == "subscribe":
        sel = active(frame["session"], "subscribe")
        fresh = proof.write(ROOT / ("sub-" + proof.digest(identity)), True, once=True)
        if sel and (not fresh or sel.get("attached") or frame.get("agentId") != sel.get("agent")
                    or sel.get("sub") not in (None, identity)):
            sel = None
    elif kind == "rows":
        reader = conn.subs.get(identity)
        if reader and not reader["agent"]:
            attempt = active(reader["engine"])
            if attempt and attempt["action"] == "rows":
                if attempt.get("reader") == identity and attempt.get("connection") == conn.source["connection"]:
                    sel = attempt
            elif attempt and "older" in attempt and (reader["arm"] or {}).get("trace") == attempt["trace"]:
                # The replacement subscription itself supplies a long-gap
                # follow-up page. Never borrow the retained pre-cut reader.
                sel = attempt
    if sel:
        sel = dict(sel, source=conn.source["connection"])
        if kind == "subscribe":
            # Keep counting every actual range even if the action can
            # no longer be attributed to one live reader.
            proof.reserve(ROOT, sel, "selected-" + sel["source"], identity)
        mark(sel, "receive", at=at)
        mark(sel, "socketRead", at=at)
    conn.queue[key].append((sel, work))


def stages(u):
    read = u.rl10.Connection.read_line
    dispatch = u.Link.dispatch
    init = u.plane.BridgeReader.__init__
    stream = u.plane.BridgeReader.stream
    put = u.plane.BridgeReader.put
    ask = u.plane.Subscription.ask
    claim = u.rpc.Ledger.claim
    page = u.plane.Subscription.page
    run = u.rpc.Rpcs.run
    decide = u.rpc.decide
    local = threading.local()
    inflight = {}

    def received(conn, *args, **kwargs):
        raw = read(conn, *args, **kwargs)
        if raw and threading.current_thread().name == "rl10-reader":
            at = time.monotonic_ns()
            try:
                frame = json.loads(raw)
            except ValueError:
                return raw
            key = parsed(frame)
            if key:
                intake(conn, key, frame, at)
        return raw

    def handler(link, frame, stream):
        key = parsed(frame)
        conn = stream.conn
        if not key or not conn.queue.get(key):
            return dispatch(link, frame, stream)
        sel, work = conn.queue[key].popleft()
        kind, identity = key[:2]
        if kind == "subscribe":
            conn.subs[identity] = dict(engine=frame["session"], agent=frame.get("agentId"), ready=False,
                                       arm=sel, pages=collections.defaultdict(collections.deque))
            readers(conn, frame["session"])
        elif kind == "unsubscribe":
            old = conn.subs.pop(identity, None)
            if old:
                readers(conn, old["engine"])
        elif kind == "rows" and identity in conn.subs:
            conn.subs[identity]["pages"][key[2]].append(sel)
        if sel:
            if "dispatch" in sel["delay"]:
                time.sleep(sel["delay"]["dispatch"])
            mark(sel, "dispatch")
            if conn.provider:
                mark(sel, "provider")
        if work and identity not in inflight:
            inflight[identity] = (sel, work)
        local.reader = sel
        try:
            return dispatch(link, frame, stream)
        finally:
            local.reader = None
            if work:
                # A duplicate/refused call started no worker. Keep the
                # original intake live until its actual worker finishes.
                held = inflight.get(identity)
                if held and held[1] == work and identity not in link.rpcs.flight:
                    inflight.pop(identity, None)
                    proof.end(work)
                elif not held or held[1] != work:
                    proof.end(work)

    def worker(rpcs, rpc, facts):
        key = u.rpc.op_of(rpc)
        local.operation = inflight.get(key, (None,))[0]
        try:
            return run(rpcs, rpc, facts)
        finally:
            local.operation = None
            proof.end(inflight.pop(key, (None, None))[1])

    def decided(path, rid, body):
        # Only a 200 from the bridge returns normally. A competing worker
        # may have won on the same request, even with identical arguments.
        result = decide(path, rid, body)
        sel = getattr(local, "operation", None)
        if sel and sel["action"] == "decide" and rid == sel["request"]:
            decision = {k: body[k] for k in ("behavior", "message", "updatedInput", "updatedPermissions") if k in body}
            proof.reserve(ROOT, sel, "accepted", dict(by=body["by"], decision=decision))
        return result

    def admitted(ledger, op, entry):
        took = claim(ledger, op, entry)
        sel = inflight.get(op, (None,))[0]
        if took and sel and entry.get("session") == sel["engine"] and entry.get("rpc") == sel["action"]:
            mark(sel, "admit")
        return took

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
        sel = getattr(sub.reader, "selection", None) if sub.n is None else getattr(local, "page", None)
        if not sel:
            return ask(sub, path, work)
        mark(sel, "read")

        def measured(t):
            answer = work(t)
            kind, value = answer
            if kind in ("built", "page"):
                rows = value.shown if kind == "built" else value["rows"]
                key = (sub.session, sub.agent, tuple(row["uuid"] for row in rows))
                mark(sel, "range", int(proof.digest(key)[:16], 16))
            mark(sel, "build")
            return answer

        return ask(sub, path, measured)

    def older(subscription, before, limit):
        sel = getattr(local, "reader", None)
        if sel and subscription.bridged and not subscription.ended:
            mark(sel, "bridged")
        local.page = sel
        try:
            return page(subscription, before, limit)
        finally:
            local.page = None

    u.rl10.Connection.read_line = received
    u.Link.dispatch = handler
    u.plane.BridgeReader.__init__ = created
    u.plane.BridgeReader.stream = first
    u.plane.BridgeReader.put = deliver
    u.plane.Subscription.ask = acquire
    u.plane.Subscription.page = older
    u.rpc.Ledger.claim = admitted
    u.rpc.Rpcs.run = worker
    u.rpc.decide = decided


def bridge(b):
    # A request's lifetime and the command's lifetime differ: a client
    # timeout cannot clear the outstanding mod work before its result.
    remote = "RW2_SOCKET" in os.environ
    setup, parse, finish = b._Handler.setup, b._Handler.parse_request, b._Handler.finish
    init, emit, apply = b.Bridge.__init__, b.Bridge.emit, b.Bridge._apply
    context = threading.local()
    pending = {}

    def created(bridge, *args, **kwargs):
        init(bridge, *args, **kwargs)
        notify = bridge.changed.notify_all

        def published():
            # Bridge.decide publishes 'decided' under this same lock. The
            # polling mod must not run before the admission witness.
            sel = getattr(context, "arm", None)
            if sel and not remote and sel["action"] == "decide":
                rid = sel["request"]
                winner = (bridge.pending.get(rid) or {}).get("decided")
                if winner and context.path == f"/requests/{rid}/decision":
                    proof.reserve(ROOT, sel, "accepted", winner)
                    mark(sel, "receive", at=context.at)
                    mark(sel, "admit")
            return notify()

        bridge.changed.notify_all = published

    def send(bridge, line):
        action = {"deliver": "send", "steer": "steer", "interrupt": "interrupt"}.get(line.get("op"))
        if action and isinstance(line.get("id"), str):
            cid = line["id"]
            pending[cid] = proof.begin(ROOT, bridge.session)
            sel = getattr(context, "arm", None)
            if sel and sel["action"] == action:
                op = proof.load(ROOT / (sel["trace"] + ".op"))
                if remote:
                    if op and (action == "interrupt" or line.get("rpc") == op):
                        proof.reserve(ROOT, sel, "command", cid)
                elif (sel.get("op") in (None, line.get("rpc")) and
                      (action == "interrupt" or line.get("text") in (sel["marker"], sel["marker"][:-1])) and
                      proof.reserve(ROOT, sel, "command", cid)):
                    mark(sel, "receive", at=context.at)
        return emit(bridge, line)

    def result(bridge, event, *args, **kwargs):
        answer = apply(bridge, event, *args, **kwargs)
        if event.get("type") == "result":
            proof.end(pending.pop(event.get("id"), None))
        return answer

    def counting(h):
        setup(h)
        h.external = False
        h.incoming, h.work, h.viewer, h.key = 0, None, None, None
        if remote:
            return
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

        def sent(data):
            if not h.external:
                return write(data)
            engine = h.server.bridge.session
            sel = active(engine)
            item = json.loads(data) if h.path == "/events" and data.startswith(b"{") else {}
            kind = item.get("type")
            if kind == "snapshot" and h.key and context.arm and context.arm["action"] == "subscribe":
                sel = context.arm
                mark(sel, "firstSnapshot")
                gate(sel)
            fence = None
            if kind in ("snapshot", "row-seen", "raised"):
                fence = ROOT / ("write-local-" + uuid.uuid4().hex)
                fence.touch()
            try:
                n = write(data)
                completion.at = time.monotonic_ns()
                return written(engine, sel, item, kind, n)
            finally:
                completion.at = None
                proof.end(fence)

        def written(engine, sel, item, kind, n):
            mark(sel, "wire", n)
            if kind == "snapshot" and h.key:
                h.viewer = ROOT / f"viewer-{engine}-{uuid.uuid4().hex}"
                proof.write(h.viewer, h.key)
            if not sel or not kind:
                return n
            if kind == "chunk" and h.key and sel.get("reader") == h.key:
                if sel["action"] == "stream":
                    marker(sel, item, False)
                elif sel["action"] == "overflow":
                    overflow(sel, h.key, item, n)
            if sel["action"] == "request" and kind in ("snapshot", "raised"):
                if notice(engine, [item] if kind == "raised" else item["pending"]):
                    mark(sel, "snapshot")
            if h.key and sel["action"] == "subscribe" and not sel.get("disk"):
                same_arm = (context.arm or {}).get("trace") == sel["trace"]
                if same_arm or sel.get("reader") == h.key:
                    uid = proof.load(ROOT / (sel["trace"] + ".position"))
                    current = uid and (kind == "row-seen" and item.get("uuid") == uid or
                                       kind == "snapshot" and item.get("cut", {}).get("main") == uid)
                    usable = current if sel["continuity"] else kind == "snapshot"
                    if usable and proof.reserve(ROOT, sel, "reader-local", h.key):
                        mark(sel, "snapshot")
            return n

        h.wfile.write = sent

    def request(h):
        ok = parse(h)
        if ok and not (h.command == "POST" and h.path == "/events" or "/wait?" in h.path):
            engine = h.server.bridge.session
            h.external = True
            context.path, context.at = h.path, time.monotonic_ns()
            sel = context.arm = active(engine)
            if h.path.startswith("/command") or h.path.endswith("/decision"):
                h.work = proof.begin(ROOT, engine)
                if sel and sel["action"] == "audit":
                    mark(sel, "inflight")
            if not remote:
                if h.path == "/events":
                    key = h.headers.get("X-MAWS-RW-Watch")
                    if proof.safe(key) and len(h.headers.get_all("X-MAWS-RW-Watch")) == 1:
                        h.key = key
                    fresh = h.key and proof.write(ROOT / ("watch-" + proof.digest(h.key)), True, once=True)
                    if sel and sel["action"] == "subscribe":
                        if (not fresh or sel["disk"] or sel["attached"] or sel.get("sub") not in (None, h.key)
                                or not proof.reserve(ROOT, sel, "selected-local", h.key)):
                            context.arm = None
                        else:
                            mark(sel, "receive", at=context.at)
                mark(sel, "wire", h.incoming)
        return ok

    def closed(h):
        try:
            finish(h)
        finally:
            proof.end(h.work)
            proof.end(h.viewer)

    b._Handler.setup, b._Handler.parse_request, b._Handler.finish = counting, request, closed
    b.Bridge.__init__, b.Bridge.emit, b.Bridge._apply = created, send, result
