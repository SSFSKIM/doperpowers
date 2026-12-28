"""What the coordinator, the runner and the client share: names, limits, the authorised request, and writes that are
on the disk when they return (docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md)."""

import hashlib
import hmac
import http.client
import json
import math
import os
import pathlib
import secrets
import urllib.parse

WIRE = 1
UNHEARD_S = 45              # a machine not heard for this long: its jobs are shown as unknown
REPORT_S = 5                # a runner reports at least this often
WAIT_S = 25                 # how long a request is held open
KEEP_ENDED_S = 7 * 86400    # a runner keeps an ended attempt's record this long after it was acknowledged
KEEP_OUTPUT_S = 3 * 86400   # and its outputs this long
CARD_ROOM = .5             # of a card's memory: of what one job there may still take of its claim, the part that nobody else is given
DISK_GB = 25                # a job that has taken more than this of a disk that runs full is ended for good, a smaller one runs again
TICKET_S = 600             # how long a leave to read an output holds
FINAL = ("finished", "cancelled", "lost")
STATES = ("queued", "granted", "running", *FINAL)


class WireError(Exception):
    """An answer that is not a success: `status`, the error's `code`, its sentence, and the whole body."""

    def __init__(self, status, body):
        self.status = status
        self.body = body if isinstance(body, dict) else {}
        self.code = self.body.get("code", "")
        super().__init__(self.body.get("error") or f"the coordinator answered {status}")


class Unreachable(Exception):
    """No answer: the request may or may not have arrived."""


def token():
    return secrets.token_urlsafe(32)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def too_long(share, submission):
    """Why a machine of which the pool has `share` doesn't take the job for its time, or None. Its owner waits until it has ended."""
    most = (share or {}).get("limit_s")
    if most and (submission.get("limit_s") or math.inf) > most:
        return f"it takes only jobs with a --limit of {most / 60:g}m or less"


def request(url, bearer, method, path, body=b"", timeout=30.0, headers=None):
    """One request to the coordinator at `url` (http://host:port): (status, headers, bytes). `body` is bytes, or
    anything json takes, or an iterator of bytes whose length `headers` say as Content-Length. Raises WireError on a 4xx or
    5xx and Unreachable when there is no whole answer."""
    parts = urllib.parse.urlsplit(url)
    kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    streamed = hasattr(body, "__next__")
    if not streamed and not isinstance(body, (bytes, bytearray)):
        body = json.dumps(body).encode()
    connection = kind(parts.hostname, parts.port, timeout=timeout)
    try:
        try:
            connection.request(method, parts.path.rstrip("/") + path, body or None, {
                "Authorization": f"Bearer {bearer}", "X-Devcloud-Wire": str(WIRE), **(headers or {})})
        except (BrokenPipeError, ConnectionResetError):
            if not streamed:        # a long body may be refused before it is all there: then the answer says why
                raise
        answer = connection.getresponse()
        data = answer.read()
    except (OSError, http.client.HTTPException) as error:
        raise Unreachable(f"{parts.hostname}: {type(error).__name__}: {error}") from None
    finally:
        connection.close()
    if answer.status >= 400:
        try:
            said = json.loads(data)
        except ValueError:
            said = {}
        raise WireError(answer.status, said)
    return answer.status, answer.headers, data


def call(url, bearer, method, path, body=b"", timeout=30.0):
    """`request`, with a JSON answer."""
    return json.loads(request(url, bearer, method, path, body, timeout)[2] or b"null")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


BLOCK = 65536


def digests(path):
    """Of each block of a file, one after the other: what a newer copy of it is compared with."""
    with open(path, "rb") as f:
        return b"".join(hashlib.blake2b(block, digest_size=16).digest() for block in iter(lambda: f.read(BLOCK), b""))


def write_durably(path, data):
    """`path` holds `data` (bytes, text or JSON) on the disk when this returns, or holds what it held before."""
    path = pathlib.Path(path)
    if not isinstance(data, (bytes, str)):
        data = json.dumps(data)
    aside = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(3)}")
    with open(aside, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(aside, path)
    sync_dir(path.parent)


def ticket(key, output, expires):
    """Leave to read one output (`<job>-<attempt>/<path>`) from its runner until `expires` (Unix seconds).
    `key` is the digest of that runner's token: the runner can make it, and it is what the record has."""
    mark = hmac.new(key.encode(), f"{expires}\n{output}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{mark}"


def ticket_holds(key, output, given, now):
    expires, _, _ = given.partition(".")
    return expires.isdigit() and int(expires) >= now and hmac.compare_digest(
        ticket(key, output, int(expires)), given)
