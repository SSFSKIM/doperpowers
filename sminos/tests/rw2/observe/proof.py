"""Private, per-scene facts shared by the controller and production child observers.

An arm publishes a new immutable trace ID. A reader takes its selection before
queueing the request; completion never looks up a newer arm by verb or session.
"""
import hashlib
import json
import os
import re
import socket
import struct
import sys
import time
import uuid


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def write(path, obj, once=False):
    temp = path.with_name(uuid.uuid4().hex)
    temp.write_text(json.dumps(obj))
    if once:
        try:
            os.link(temp, path)
        except FileExistsError:
            return False
        finally:
            temp.unlink()
    else:
        temp.replace(path)
    return True


def load(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def safe(engine):
    return isinstance(engine, str) and re.fullmatch(r"[a-f0-9-]{36}", engine)


def select(root, engine, action=None):
    if safe(engine):
        sel = load(root / ("arm-" + engine))
        if sel and sel["engine"] == engine and (not action or action == sel["action"]):
            return sel


def mark(root, sel, stage, size=0, at=None):
    if not sel:
        return
    at = time.monotonic_ns() if at is None else at
    conn = sel.get("source")
    suffix = f" {conn}" if conn and sel["action"] not in ("stream", "overflow") else ""
    with (root / sel["trace"]).open("a") as f:
        f.write(f"{at} {stage} {size}{suffix}\n")


def reserve(root, sel, name, value):
    path = root / (sel["trace"] + "." + name)
    if write(path, value, once=True) or load(path) == value:
        return True
    mark(root, sel, "ambiguous")
    return False


def connection(root):
    return load(root / "connected", {}).get("connection")


def reader(root, engine, conn, wanted=None):
    # A trace may not borrow a second responder's or a child's output.
    candidates = []
    if conn:
        current = load(root / ("readers-" + engine), {})
        if current.get("connection") == conn:
            candidates = current["main"]
    else:
        for path in root.glob("viewer-" + engine + "-*"):
            if key := load(path):
                candidates.append(key)
    if wanted is not None:
        candidates = [key for key in candidates if key == wanted]
    if len(candidates) != 1:
        return {"ambiguous": True} if candidates else {}
    return dict(connection=conn, reader=candidates[0])


def begin(root, engine):
    if safe(engine):
        file = root / f"work-{engine}-{uuid.uuid4().hex}"
        file.touch()
        return file


def end(work):
    if work:
        work.unlink(missing_ok=True)


def busy(root, engine):
    return any(root.glob("work-" + engine + "-*"))


def peer_pid(sock):
    if sys.platform == "darwin":
        return sock.getsockopt(0, 2)  # SOL_LOCAL, LOCAL_PEERPID
    return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
