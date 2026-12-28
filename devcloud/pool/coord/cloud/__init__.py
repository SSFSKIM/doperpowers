"""The clouds, as the coordinator uses them (the contract: "A cloud, as the coordinator uses it" in
docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md). One module per provider, each on the provider's REST API.

What a caller may conclude is the point of these modules. `No` is the cloud's word that it refused and that nothing of the
request will happen; None from `get` is its word that there is no such machine. Everything else that keeps an answer away (a
dropped connection, a 5xx, a rate limit, a body cut short, a request still under way when a call's time is up) is `NotKnown`,
and the same request may be sent again. One call takes at most about a minute.

Beside the contract's methods an account has three flags:
    STOPS           a stopped machine costs less than a running one
    BILLED_HOURLY   a started hour is billed whole
    METADATA        a machine can read the `metadata` pairs; where it can't, `create` takes and drops them, and what the machine needs
                    at its first boot has to be in `user_data` as well"""

import dataclasses
import datetime
import http.client
import json
import os
import pathlib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

KINDS = ("quota", "unavailable", "limit", "invalid", "unpaid")     # unpaid: the account's billing is off, and nothing starts at all
CALL_S = 50             # what a call may take before it says that it doesn't know; one more request may be on its way then
REQUEST_S = 20          # and one request of it
KEEP_PRICES_S = 86400


class No(Exception):
    """The cloud refused, and nothing of the request will happen."""

    def __init__(self, kind, text):
        assert kind in KINDS, kind
        super().__init__(text)
        self.kind, self.text = kind, text

    def __repr__(self):
        return f"No({self.kind!r}, {self.text!r})"


class NotKnown(Exception):
    """No answer to go by: what was asked may or may not have happened, or may still."""


@dataclasses.dataclass
class Seen:
    name: str
    place: str
    power: str                  # starting | on | stopping | off
    labels: dict
    made: int                   # unix
    started: Optional[int]      # unix; None where the cloud doesn't say
    spot: bool
    type: str
    address: Optional[str]
    disk_gb: Optional[int] = None   # where it is paid for apart from the machine


def open_account(provider, secret, vars, state_dir):
    """The account; asks the cloud nothing yet. `state_dir` is where price lists are kept."""
    if provider == "hetzner":
        from .hetzner import Hetzner as Account
    elif provider == "gce":
        from .gce import Gce as Account
    else:
        raise ValueError(f"no cloud provider {provider!r}")
    return Account(secret, vars or {}, state_dir)


class Clock:
    """A call's time."""

    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def left(self):
        return self.end - time.monotonic()

    def sleep(self, seconds, what):
        if self.left() <= seconds:
            raise NotKnown(f"{what} is still under way")
        time.sleep(seconds)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would turn a POST into a GET and carry the credential elsewhere."""

    def redirect_request(self, *args):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def request(clock, method, url, headers, data=None):
    """(status, the JSON object it answered with). Whatever is not a whole answer is `NotKnown`; so is a success that can't be read."""
    host = urllib.parse.urlsplit(url).netloc
    if clock.left() <= 0:
        raise NotKnown(f"no time left to ask {host}")
    status = trouble = None
    try:
        asked = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            answer = _opener.open(asked, timeout=max(1, min(REQUEST_S, clock.left())))
        except urllib.error.HTTPError as e:
            answer = e
        with answer:
            status, parts = answer.status, []
            while part := answer.read1(1 << 20):
                parts.append(part)
                if clock.left() <= 0:
                    raise TimeoutError
        body = json.loads(b"".join(parts))
    except (OSError, http.client.HTTPException, ValueError) as e:
        # Raised below, outside this block: an exception here may hold a header, and so the credential, and would stay reachable
        # from the new one.
        cause = getattr(e, "reason", None)
        trouble = type(cause if isinstance(cause, Exception) else e).__name__
    if trouble is not None:
        raise NotKnown(f"no whole answer from {host} ({trouble}{f', status {status}' if status else ''})")
    if not isinstance(body, dict) or 300 <= status < 400:
        raise NotKnown(f"an answer from {host} that makes no sense (status {status})")
    return status, body


def words(text, *secrets):
    """A cloud's sentence, fit for one line of a log."""
    text = " ".join(str(text).split())
    for secret in secrets:
        if secret:
            text = text.replace(secret, "…")
    return text[:400]


def unix(text):
    # Python 3.10 reads neither Z nor other than three or six decimals.
    whole, _, zone = text.replace("Z", "+00:00").partition(".")
    if zone:
        whole += zone.lstrip("0123456789")
    return int(datetime.datetime.fromisoformat(whole).timestamp())


class PriceList:
    """A provider's prices, from a file under a day old, else read anew. An older one serves while they can't be read."""

    def __init__(self, state_dir, name, read):
        self.path = pathlib.Path(state_dir) / name
        self.read = read
        self.lock = threading.Lock()
        self.held = None        # {"read": unix, "prices": …}
        self.again = 0          # no reading before this, after one that failed

    def get(self, clock):
        with self.lock:
            if self.held is None:
                try:
                    self.held = json.loads(self.path.read_text())
                    self.held["read"] + 0, self.held["prices"]
                except (OSError, ValueError, KeyError, TypeError):
                    self.held = None
            if (self.held is None or not 0 <= time.time() - self.held["read"] < KEEP_PRICES_S) and time.time() >= self.again:
                try:
                    self.held = dict(read=int(time.time()), prices=self.read(clock))
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    part = self.path.with_name(f".{self.path.name}.{os.getpid()}.{threading.get_ident()}")
                    part.write_text(json.dumps(self.held))
                    part.replace(self.path)
                except (No, NotKnown, OSError, ValueError, LookupError, TypeError, AttributeError):
                    self.again = time.time() + 600
            return self.held and self.held["prices"]
