"""The person's Macs, as a host that sessions move to and from reaches them
(`devcloud vm up --enroll`, the descriptor's DEVCLOUD_MOVES). A moved session
goes on using files and commands on the Mac it came from, and the way home
starts here, so the host has each Mac under the names sessions use for it,
its host key beforehand (nobody is there to answer ssh's question), and a key
of its own that the Macs admit. That key is made here and never leaves; its
public half is put on the Macs by the driver (driver/macs.py), which also takes
it off.

The Macs are the profile's `macs.toml`:

    [[mac]]
    names = ["laptop", "book"]       # what `ssh <name>` is said with; the Macs reach each other by the first
    address = "100.64.0.7"           # on the tailnet
    host_key = "ssh-ed25519 AAAA…"   # its /etc/ssh/ssh_host_ed25519_key.pub
    port = 2222                      # optional: where sshd answers, unless it is 22

`port` is for a Mac whose application firewall holds up connections that come
from elsewhere: `tailscale serve --bg --tcp 2222 tcp://localhost:22` there hands
them on from the Mac itself, past it.

Read by both ends, so it is in the library they share. Python 3.11+."""

import contextlib
import dataclasses
import os
import pathlib
import re
import tomllib

from . import ledger, proc

FILE = "macs.toml"
KEY = ".ssh/devcloud_macs"          # under the user's home
SSH_CONFIG = pathlib.Path("/etc/ssh/ssh_config.d/10-devcloud-macs.conf")
KNOWN = pathlib.Path("/etc/devcloud/known_macs")
PRIVATE_TMP = pathlib.Path("/private/tmp")
SYSCTL = pathlib.Path("/etc/sysctl.d/60-devcloud-macs.conf")

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}\Z")
_ADDRESS = re.compile(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,252}\Z")
_HOST_KEY = re.compile(r"((?:ssh|ecdsa)-[a-z0-9-]+ [A-Za-z0-9+/]+={0,3})(?: [^\n]*)?\Z")


@dataclasses.dataclass(frozen=True)
class Mac:
    names: tuple
    address: str
    host_key: str      # without its comment
    port: int = 22

    @property
    def name(self):
        return self.names[0]


def read(profile_dir):
    """The profile's Macs, () without the file; ValueError says what is wrong with it."""
    path = pathlib.Path(profile_dir) / FILE
    try:
        table = tomllib.loads(path.read_text())
    except FileNotFoundError:
        return ()
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{FILE} does not parse ({error})") from None
    found, taken = [], set()
    entries = table.pop("mac", None)
    if table or not isinstance(entries, list) or not entries or not all(isinstance(e, dict) for e in entries):
        raise ValueError(f"{FILE} holds [[mac]] entries and nothing else")
    for index, entry in enumerate(entries):
        where = f"{FILE}: [[mac]] #{index + 1}"
        if set(entry) - {"port"} != {"names", "address", "host_key"}:
            raise ValueError(f"{where} has names, address and host_key, maybe a port, and nothing else")
        names, address, key, port = entry["names"], entry["address"], entry["host_key"], entry.get("port", 22)
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and _NAME.match(n) for n in names):
            raise ValueError(f"{where}: names is a list of ssh host names")
        if not isinstance(address, str) or not _ADDRESS.match(address):
            raise ValueError(f"{where}: address is not one")
        match = _HOST_KEY.match(key.strip()) if isinstance(key, str) else None
        if not match:
            raise ValueError(f"{where}: host_key is not a public key's line")
        if type(port) is not int or not 0 < port < 65536:
            raise ValueError(f"{where}: port is not one")
        if taken & {*names, address}:
            raise ValueError(f"{where}: {', '.join(sorted(taken & {*names, address}))} is another Mac's")
        taken |= {*names, address}
        found.append(Mac(tuple(names), address, match[1], port))
    return tuple(found)


def ssh_config(macs, known=KNOWN):
    """What every ssh on the host reads of the Macs. Each is known by an alias, so a changed address finds the same key. The first ssh to a
    Mac leaves its connection open for the next ones, which take 0.3 s in place of 1.7 from a cloud to a home. sshd lets ten commands share
    one (its MaxSessions); ssh makes a connection of its own for each one more. The questions to the Mac end a connection that broke, which
    would hold up every later command, but only after minutes: a Mac under heavy load answers late."""
    blocks = ["# Written by devcloud (boot step 8) from the profile's macs.toml; edits here are lost at the next reconcile.\n"]
    for mac in macs:
        patterns = dict.fromkeys([*mac.names, mac.address])
        blocks.append(f"Host {' '.join(patterns)}\n  HostName {mac.address}\n  Port {mac.port}\n  HostKeyAlias {_alias(mac)}\n"
                      f"  GlobalKnownHostsFile {known}\n  IdentityFile ~/{KEY}\n  IdentitiesOnly yes\n"
                      "  ControlMaster auto\n  ControlPath ~/.ssh/devcloud-%C\n  ControlPersist 10m\n"
                      "  ServerAliveInterval 30\n  ServerAliveCountMax 10\n")
    return "\n".join(blocks)


def known_hosts(macs):
    return "".join(f"{_alias(mac)} {mac.host_key}\n" for mac in macs)


def _alias(mac):
    return f"devcloud-mac-{mac.name}"


def seat(user, name, macs, config=SSH_CONFIG, known=KNOWN, private_tmp=PRIVATE_TMP, ledger_path=None,
         sysctl=SYSCTL):
    """Makes the host one that sessions move to and from: the Macs' ssh configuration, this host's key for them, and the
    name macOS has for /tmp, which a session's files and transcript use. Run at every boot and reconcile."""
    key = user.home / KEY
    ledger.add(key, ledger_path)
    _own_key(user, name, key)
    proc.write_file(known, known_hosts(macs), mode=0o644, dir_mode=0o755)
    proc.write_file(config, ssh_config(macs, known), mode=0o644, dir_mode=0o755)
    if not os.path.lexists(private_tmp):
        private_tmp.parent.mkdir(mode=0o755, exist_ok=True)
        private_tmp.symlink_to("/tmp")
    _send_through_loss(sysctl)
    return ("the Macs " + ", ".join(mac.name for mac in macs) + " by ssh with this host's own key") if macs else \
        f"no Mac to reach by ssh (the profile has no {FILE})"


def _send_through_loss(path):
    """What the host sends a Mac crosses an ocean and the home's Wi-Fi, where packets get lost, and TCP's usual sender takes
    every loss for a full line: 6 MB took 49 s and more, and 7 to 9 s with BBR. A container cannot set it, and goes without."""
    proc.write_file(path, "net.ipv4.tcp_congestion_control = bbr\n", mode=0o644, dir_mode=0o755)
    with contextlib.suppress(proc.StepError):
        proc.run(["sysctl", "-q", "-p", str(path)], timeout=20)


def _own_key(user, name, key):
    """The host's key for the Macs, made once. The public half, which the driver puts on them, is always the one that is its."""
    env = user.env()
    if not key.exists():
        proc.as_user(user, lambda: key.parent.mkdir(mode=0o700, exist_ok=True))
        proc.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)], user=user, env=env,
                 log="home", timeout=60)
    text = proc.run(["ssh-keygen", "-y", "-f", str(key)], user=user, env=env, log="home", capture=True, timeout=60)
    proc.as_user(user, lambda: proc.write_file(key.with_name(key.name + ".pub"), text, mode=0o644))
