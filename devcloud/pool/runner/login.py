"""Lets in whom the coordinator sends (coord/login.py): one line, for the user the runner works as, in the second of the two files that
sshd reads unless told otherwise. The first is where a cloud's agent rewrites what it finds. What else is in the second stays."""

import os
import pathlib
import pwd

from .. import wire

FILE = pathlib.Path(".ssh/authorized_keys2")
SSHD = pathlib.Path("/etc/ssh")
BASE = pathlib.Path(".local/share/devcloud-pool")      # where `devcloud add` puts a runner. One of a test's, elsewhere, speaks for no machine
MARK = b" devcloud-pool-login"


def real(base, home=None):
    """Whether this is the machine's own runner, not a test's beside it."""
    return base.resolve() == ((home or pathlib.Path.home()) / BASE).resolve()


def admit(ca, principal, base, home=None, sshd=SSHD):
    """What a host needs to know to log in, or None where that can't work."""
    home = home or pathlib.Path.home()
    key = sshd / "ssh_host_ed25519_key.pub"
    if not real(base, home) or not key.exists() or not second_is_read(sshd):
        return None
    put(home / FILE, f'cert-authority,principals="{principal}" {ca}'.encode() + MARK)
    return {"user": pwd.getpwuid(os.getuid()).pw_name, "host_key": " ".join(key.read_text().split()[:2])}


def forget(base, home=None):
    home = home or pathlib.Path.home()
    if real(base, home):
        put(home / FILE, None)


def second_is_read(sshd):
    """Whether no configuration that can be read here names other files."""
    for path in [sshd / "sshd_config", *sorted(sshd.glob("sshd_config.d/*.conf"))]:
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        if any(words[0].lower() == "authorizedkeysfile" and not any(w.endswith("authorized_keys2") for w in words)
               for words in (line.replace("=", " ").split() for line in lines) if words):
            return False
    return True


def put(path, line):
    """`line` in place of the one that was put there before, or nothing."""
    old = path.read_bytes() if path.exists() else b""
    lines = [had for had in old.splitlines() if not had.rstrip().endswith(MARK)] + ([line] if line else [])
    new = b"".join(had + b"\n" for had in lines)
    if new != old:
        path.parent.mkdir(mode=0o700, exist_ok=True)
        if new:
            wire.write_durably(path, new)
        else:
            path.unlink()
    if new:
        path.chmod(0o600)       # sshd ignores a file that others may write
