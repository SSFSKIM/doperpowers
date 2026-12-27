"""`ssh`: a shell or a command on a machine by hand. The way in is the pool's own wherever the machine has it, so that it is the same on
every host: a key of this host, signed by the coordinator for the machine (coord/login.py). Elsewhere it is the person's."""

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile

from .. import wire
from .common import REFUSED, ClientError, cache
from .run import shell_line
from .show import listed, one

PORT = 22


def shell(link, name, command):
    machine = one(listed(link), name)
    words = pools(link, machine) or persons(machine)
    sys.stdout.flush()
    os.execvp("ssh", ["ssh", *words, *([shell_line(command)] if command else [])])


def options(*given):
    return [word for option in given for word in ("-o", option)]


def persons(machine):
    name, address = machine["name"], machine.get("ssh")
    if not address:
        raise ClientError(REFUSED, f"the pool has no ssh address for {name}. Give it one: devcloud add <ssh target> --name {name}")
    met = []
    if machine.get("cloud") and machine["cloud"].get("name") == name:       # one the pool made: nobody has met it before, and its address comes round again
        known = cache() / "known_hosts"
        known.parent.mkdir(parents=True, exist_ok=True)
        met = options("StrictHostKeyChecking=accept-new", f"HostKeyAlias={name}", f"UserKnownHostsFile={known}", "LogLevel=ERROR")
    return [*met, "--", address]


def pools(link, machine):
    name, facts = machine["name"], machine.get("facts") or {}
    if not machine.get("reachable") or not facts.get("login"):
        return None
    at = cache() / "login"
    at.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        said = json.loads(link.ask("POST", f"/v1/machines/{name}/login", json.dumps({"key": own_key(at)}).encode())[1])
        reach(said["address"])
    except (wire.WireError, wire.Unreachable, OSError, ValueError, subprocess.SubprocessError):
        return None             # from here only the person's own way can lead there
    certificate, known = at / f"{name}-cert.pub", at / f"{name}.known"
    put(certificate, said["certificate"])
    put(known, f"{name} {said['host_key']}\n")
    # Without the person's settings, which may name another port or a connection that stands already.
    return ["-F", "none", *options(f"IdentityFile={quoted(at / 'key/id_ed25519')}", f"CertificateFile={quoted(certificate)}", f"HostKeyAlias={name}",
                     f"UserKnownHostsFile={quoted(known)}", "GlobalKnownHostsFile=/dev/null", "StrictHostKeyChecking=yes",
                     "HostKeyAlgorithms=ssh-ed25519", "LogLevel=ERROR"), "--", f"{said['user']}@{said['address']}"]


def reach(address):
    socket.create_connection((address, PORT), 5).close()


def own_key(at):
    """This host's public key, made the first time."""
    if not (at / "key").exists():
        with tempfile.TemporaryDirectory(dir=at) as aside:
            os.mkdir(f"{aside}/key", 0o700)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", socket.gethostname(), "-f", f"{aside}/key/id_ed25519"],
                           check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            try:
                os.rename(f"{aside}/key", at / "key")
            except OSError:
                if not (at / "key").exists():       # else another command was first
                    raise
    return (at / "key/id_ed25519.pub").read_text()


def put(path, text):
    """Whole, whatever other command writes it at this moment."""
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(text)
    pathlib.Path(f.name).replace(path)


def quoted(path):
    """A path as an option of ssh reads it, which splits at spaces and expands percent signs."""
    return '"' + str(path).replace("%", "%%") + '"'
