#!/usr/bin/env python3
"""An inbox socket that answers a liveness probe and refuses every frame:
refusing_inbox.py <socket> <count file>.

A connection that sends nothing (sminos.socket_ok's probe) is closed; one
that sends a frame is closed before it is read, so a frame larger than the
socket's buffer fails in the sender's sendall (SendFailed "before": a failed
attempt, counted). Each refused frame adds a line to <count file>. Ends when
its socket's directory is gone, or after 900 s.
"""
import os
import select
import socket
import sys
import time

path, out = sys.argv[1], sys.argv[2]
try:
    os.unlink(path)
except FileNotFoundError:
    pass
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
tmp = path + ".t"
srv.bind(tmp)
srv.listen(16)
os.rename(tmp, path)
srv.settimeout(1)
end = time.time() + 900
while time.time() < end and os.path.isdir(os.path.dirname(path)):
    try:
        c, _ = srv.accept()
    except socket.timeout:
        continue
    r, _, _ = select.select([c], [], [], 0.5)
    data = c.recv(1, socket.MSG_PEEK) if r else b""
    c.close()
    if data:
        with open(out, "a") as f:
            f.write("refused\n")
