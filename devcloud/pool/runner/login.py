"""Lets in whom the coordinator sends (coord/login.py): a line of its own for the user the runner works as, in the second of the two
files that sshd reads unless told otherwise. The first belongs to the person, and to a cloud's agent that rewrites it."""

import os
import pathlib
import pwd

from .. import wire

FILE = pathlib.Path(".ssh/authorized_keys2")
HOST_KEY = pathlib.Path("/etc/ssh/ssh_host_ed25519_key.pub")
BASE = pathlib.Path(".local/share/devcloud-pool")      # where `devcloud add` puts a runner. One of a test's, elsewhere, speaks for no machine
MARK = "# devcloud pool: written by its runner\n"


def ours(path, base, home):
    """Whether it may be written or removed."""
    if base.resolve() != (home / BASE).resolve():
        return False
    try:
        return path.read_text().startswith(MARK)
    except FileNotFoundError:
        return True


def admit(ca, name, base, home=None, host_key=HOST_KEY):
    """What a host needs to know to log in, or None where that can't work."""
    home = home or pathlib.Path.home()
    path = home / FILE
    if not host_key.exists() or not ours(path, base, home):
        return None
    text = f'{MARK}cert-authority,principals="{name}" {ca}\n'
    if not path.exists() or path.read_text() != text:
        path.parent.mkdir(mode=0o700, exist_ok=True)
        wire.write_durably(path, text)
    path.chmod(0o600)       # sshd ignores a file that others may write
    return {"user": pwd.getpwuid(os.getuid()).pw_name, "host_key": " ".join(host_key.read_text().split()[:2])}


def forget(base, home=None):
    home = home or pathlib.Path.home()
    path = home / FILE
    if ours(path, base, home):
        path.unlink(missing_ok=True)
