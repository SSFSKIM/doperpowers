"""One connection to the coordinator, kept for everything a command asks: a submission and the whole stream after it cost
one handshake, which `open` starts while git still reads the worktree."""

import http.client
import json
import os
import socket
import threading
import urllib.parse

from .. import wire
from .common import REFUSED, UNREACHABLE, ClientError

CONNECT_S = 10


class Link:
    def __init__(self, url, token):
        self.url = url
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ClientError(REFUSED, f"the coordinator's url {url!r} is not http://<address>:<port>")
        self.host = parts.hostname
        self._base = parts.path.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}", "X-Devcloud-Wire": str(wire.WIRE)}
        kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        self._connection = kind(parts.hostname, parts.port, timeout=CONNECT_S)
        self._opening = None
        self._failed = None

    def open(self):
        """Begins to connect; the first `ask` waits for it."""
        def connect():
            try:
                self._connection.connect()
            except OSError as error:
                self._failed = error
        self._opening = threading.Thread(target=connect, daemon=True)
        self._opening.start()

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def ask(self, method, path, body=b"", more=None, timeout=30.0):
        """(headers, bytes) of one request; `more` is a file whose rest follows `body`. Raises wire.WireError for an
        answer that is a no, wire.Unreachable when there is no whole answer."""
        size = len(body)
        if more:
            begin = more.tell()
            size += os.fstat(more.fileno()).st_size - begin
        connection = self._connection
        try:
            self._connect()
            connection.sock.settimeout(timeout)
            connection.putrequest(method, self._base + path, skip_accept_encoding=True)
            for name, value in self._headers.items():
                connection.putheader(name, value)
            if size or method != "GET":
                connection.putheader("Content-Length", str(size))
            try:
                connection.endheaders(body or None)
                if more:
                    connection.send(more)
            except (BrokenPipeError, ConnectionResetError):
                pass            # a no can come, and the connection end, before the whole body went: it is read below
            answer = connection.getresponse()
            data = answer.read()
        except (OSError, http.client.HTTPException) as error:
            self.close()
            what = "timed out" if isinstance(error, (TimeoutError, socket.timeout)) else str(error) or type(error).__name__
            raise wire.Unreachable(f"{self.host}: {what}") from None
        except BaseException:   # a signal: half an exchange is no place to go on from
            self.close()
            raise
        if answer.status >= 400:
            try:
                said = json.loads(data)
            except ValueError:
                said = {}
            raise wire.WireError(answer.status, said)
        return answer.headers, data

    def _connect(self):
        if self._opening:
            self._opening.join()
            self._opening = None
            if self._failed:
                error, self._failed = self._failed, None
                raise error
        if self._connection.sock is None:
            self._connection.connect()

    def fetch(self, path, method="GET", body=b"", timeout=60.0):
        """(headers, bytes) at `path`, for a command that asks once."""
        try:
            return self.ask(method, path, body, timeout=timeout)
        except wire.WireError as error:
            raise refusal(error) from None
        except wire.Unreachable as error:
            raise unreachable(error) from None

    def call(self, method, path, body=None, timeout=30.0):
        """`ask` with JSON both ways, for a command that asks once: every failure is the sentence it ends with."""
        try:
            data = self.ask(method, path, b"" if body is None else json.dumps(body).encode(), timeout=timeout)[1]
            return json.loads(data or b"null")
        except wire.WireError as error:
            raise refusal(error) from None
        except wire.Unreachable as error:
            raise unreachable(error) from None
        except ValueError:
            raise ClientError(UNREACHABLE, f"{self.url} answered something that is not the pool's. Look at \"url\" "
                                           "in ~/.config/devcloud/pool.json") from None


def refusal(error):
    """The coordinator's no as the command's end. Its sentence says what to do; two of the transport's own don't."""
    text = str(error)
    if error.status == 401:
        text += ". This machine's token is not one the coordinator knows; get another with: " \
                "devcloud pool coordinator <ssh target>"
    elif error.code == "none-fits":
        text = f"no machine can take this job: {text.rstrip('. ')}. See what there is with: devcloud machines"
    elif error.code == "machine-in-use":
        text = f"{text.rstrip('. ')}. Take it out with: devcloud machines <name> --state out, and run this again when its jobs " \
               "are over. One that is gone for good with jobs open is first declared lost, on the coordinator's machine: " \
               "python3 -m pool.coord admin --dir <state> lost <name>"
    elif error.code == "version":
        text += ". Update the devcloud plugin here, or the coordinator with: devcloud pool coordinator <ssh target>"
    return ClientError(REFUSED, text)


def unreachable(error):
    return ClientError(UNREACHABLE, f"the coordinator does not answer ({error}). Jobs that run go on without it; try again "
                                    "in a minute, and if it stays so look whether this machine is on the tailnet")
