"""devcloud's lines in a Mac's ~/.ssh/authorized_keys: one for each host that
sessions move to (`vm up --enroll`), by which that host opens a shell there.
macs.py runs this file on each Mac, its text on standard input
(`python3 -I - <verb> ...`; Python 3.9, standard library alone):

    list                       changes nothing
    add <host> <key>           the host's line, in place of any earlier one of its own; <key> is the
                               base64 word of an ssh-ed25519 public key
    drop <host>...             their lines out

<host> is <name>@<account>.<server id>: the account can tell that the server is gone, and
the id tells it from a later one of the same name.

Each prints {"hosts": [...]}, the hosts that have a line afterwards.

The file is the person's. A line is devcloud's only when it is in every part
as `add` writes it; every other byte stays as it is. A change is written to a
new file beside it, which then takes its place, so a full disk or a crash
leaves the old one whole, and a change someone else made meanwhile is read
again instead of overwritten."""

import contextlib
import fcntl
import json
import os
import re
import stat
import sys
import tempfile

# Tailscale's own two ranges: a tailnet machine's address is in one of them whatever the tailnet. And the Mac itself, which
# is where sshd sees a connection come from that `tailscale serve` hands on (macs.toml's `port`); only the tailnet reaches it.
FROM = "100.64.0.0/10,fd7a:115c:a1e0::/48,127.0.0.1,::1"
MARK = "devcloud-host:"
HOST = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?@[a-z0-9][a-z0-9-]{0,39}\.[A-Za-z0-9_-]{1,64}"
KEY = r"AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}"
# `from` is left open here: a line that an earlier devcloud wrote with other ranges is still its own.
OURS = re.compile((r'from="[^"\\]*" ssh-ed25519 (?:%s) %s(%s)\r?\n?' % (KEY, MARK, HOST)).encode())
TRIES = 5


def host_of(line):
    match = OURS.fullmatch(line)
    return match[1].decode() if match else None


def hosts(data):
    return [host for host in map(host_of, data.splitlines(keepends=True)) if host]


def without(data, names):
    return b"".join(line for line in data.splitlines(keepends=True) if host_of(line) not in names)


def with_line(data, host, key):
    data = without(data, {host})
    if data and not data.endswith(b"\n"):
        data += b"\n"
    return data + f'from="{FROM}" ssh-ed25519 {key} {MARK}{host}\n'.encode()


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read(), stat.S_IMODE(os.fstat(f.fileno()).st_mode)
    except FileNotFoundError:
        return None, 0o600


def change(path, how, before_replace=lambda: None):
    """`how(bytes)` in place of the file's content. Returns the new content."""
    path = os.path.realpath(path)       # a link to a file kept elsewhere stays one
    for _ in range(TRIES):
        old, mode = read(path)
        new = how(old or b"")
        if new == (old or b""):
            return new
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd, beside = tempfile.mkstemp(prefix=".authorized_keys.devcloud-", dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(new)
                f.flush()
                os.fchmod(f.fileno(), mode)
                os.fsync(f.fileno())
            before_replace()
            if read(path) != (old, mode):
                continue
            os.replace(beside, path)
            return new
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(beside)
    raise OSError(f"{path} was changed by something else each time")


@contextlib.contextmanager
def alone(home):
    """One run of this at a time, on this machine."""
    folder = os.path.join(home, ".local", "state", "devcloud", "locks")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "authorized_keys.lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def main(argv, home=None):
    home = home or os.path.expanduser("~")
    path = os.path.join(home, ".ssh", "authorized_keys")
    verb, words = (argv[0], argv[1:]) if argv else ("", [])
    named = all(re.fullmatch(HOST, w) for w in (words[:1] if verb == "add" else words))
    if verb == "list" and not words:
        got = read(path)[0] or b""
    elif verb == "add" and len(words) == 2 and named and re.fullmatch(KEY, words[1]):
        with alone(home):
            got = change(path, lambda data: with_line(data, *words))
    elif verb == "drop" and words and named:
        with alone(home):
            got = change(path, lambda data: without(data, set(words)))
    else:
        print("usage: list | add <host> <key> | drop <host>...", file=sys.stderr)
        return 2
    print(json.dumps({"hosts": hosts(got)}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except OSError as error:
        print(f"authorized_keys: {error.strerror or error}", file=sys.stderr)
        sys.exit(1)
