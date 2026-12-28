"""One command's world: where the profile, the seed and the driver's own
state live (§8), Secret Manager, the providers of every account, SSH to the
hosts, the tailnet and the desk. Commands take a Context; tests build one
from stand-ins."""

import contextlib
import dataclasses
import fcntl
import functools
import json
import os
import pathlib
import re
import secrets as secrets_mod
import socket
import subprocess
import sys
import time

from devcloudlib import macs as macs_file

from . import compare, hostfile
from . import labels as label_rules
from . import tailnet as tailnet_mod
from . import profile as profile_mod
from . import provider
from . import macs as macs_mod
from .errors import FAILED, UNUSABLE, USAGE, DriverError, NotOwned
from .gsm import SecretManager
from .hostctl import Host, alias
from .ssh import Ssh


def local_timezone(link="/etc/localtime"):
    try:
        _, found, zone = os.readlink(link).partition("/zoneinfo/")
    except OSError:
        return None
    return zone if found else None


PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[1]
sha256_file = provider.sha256_file


@dataclasses.dataclass(frozen=True)
class Paths:
    profile: pathlib.Path    # the profile's devcloud/ directory
    state: pathlib.Path      # ~/.local/state/devcloud
    seed: pathlib.Path

    @classmethod
    def from_env(cls, env):
        home = pathlib.Path(env.get("HOME") or pathlib.Path.home())
        return cls(profile=pathlib.Path(env.get("DEVCLOUD_PROFILE") or home / ".claude" / "devcloud"),
                   state=home / ".local" / "state" / "devcloud",
                   seed=pathlib.Path(env.get("DEVCLOUD_SEED_FILE") or home / ".config" / "devcloud" / "seed.json"))

    @property
    def key(self):
        return self.state / "ssh" / "id_ed25519"

    @property
    def known_hosts(self):
        return self.state / "ssh" / "known_hosts"

    @property
    def reap_log(self):
        return self.state / "reap.log"

    @property
    def adopted(self):
        return self.state / "adopted"


@dataclasses.dataclass
class Entry:
    """One labeled server of one account."""
    account: profile_mod.Account
    client: provider.Client
    vm: dict

    @property
    def host(self):
        return Host(name=self.vm["name"], alias=alias(self.account.name, self.vm["id"]),
                    public=self.vm.get("public_ipv4"))


class Context:
    def __init__(self, paths, env=None, secrets=None, remote=None, clock=time.time, sleep=time.sleep,
                 out=sys.stdout, err=sys.stderr, machine=None, tailnet=None, sminos_machines=None, creator=None,
                 timeouts=None, plugin=PLUGIN_DIR, key_pushed=None, token_hex=None, monotonic=time.monotonic,
                 host_file=None, tailnet_api=None, thread=None, timezone=None, setup_here=None, is_here=None,
                 at_mac=None):
        self.paths = paths
        self.env = dict(os.environ if env is None else env)
        self.clock = clock
        self.sleep = sleep
        self.out = out
        self.err = err
        self.machine = machine or label_rules.machine(socket.gethostname())
        self.plugin = pathlib.Path(plugin)
        self.timeouts = timeouts
        self._secrets = secrets
        self._remote = remote
        self._profile = None
        self._macs = None
        self._clients = {}
        self.tailnet = tailnet or tailnet_nodes
        # The Tailscale API, for the nodes of a host the driver is done with (tailnet.remove).
        self.tailnet_api = tailnet_api or tailnet_mod.Api()
        # `sminos machines`' stdout, or None when there is no answer; the argument is its timeout.
        self.sminos_machines = sminos_machines or (lambda timeout: run_sminos_machines(self.env, timeout))
        identity = functools.cache(lambda: session_creator(self.env))
        self.creator = creator or (lambda: identity()[:2])
        # The thread a name is, as sminos answers it (§4 of EN.G1's plan); DriverError in `vm owner`'s words.
        self.thread = thread or (lambda name: sminos_thread(self.env, name))
        self.creator_project = (lambda: None) if creator else functools.cache(
            lambda: creator_project(self.env, identity()[2], self.thread))
        self.key_pushed = key_pushed or (lambda: key_in_remote(self))
        self.token_hex = token_hex or (lambda: secrets_mod.token_hex(2))
        self.monotonic = monotonic
        # A project's devenv/host.toml: (text or None, where it was read).
        self.host_file = host_file or (lambda project: hostfile.read(project, os.getcwd(), self.env))
        # This Mac's time zone, which a host it makes takes; None where it cannot be read.
        self.timezone = timezone or local_timezone
        # What a new Claude Code session loads on this Mac (compare.py); DriverError without an answer.
        self.setup_here = setup_here or (lambda: compare.here(self))
        # Whether a Mac of macs.toml is this one, and devcloud's lines in a Mac's authorized_keys (macs.py).
        self.is_here = is_here or (lambda mac: address_is_here(mac.address))
        self.at_mac = at_mac or (lambda mac, args: macs_mod.ask(mac, args, within=self.remaining()))
        self._deadline = None

    # --- lazily loaded --------------------------------------------------------------

    @property
    def profile(self):
        if self._profile is None:
            self._profile = profile_mod.load(self.paths.profile)
        return self._profile

    @property
    def macs(self):
        """The person's Macs (macs.toml), whose hosts' keys macs.py looks after."""
        if self._macs is None:
            try:
                self._macs = macs_file.read(self.paths.profile)
            except (OSError, ValueError) as error:
                raise DriverError(USAGE, str(error)) from None
        return self._macs

    def reload_profile(self):
        self._profile = self._macs = None
        self._clients = {}

    @property
    def secrets(self):
        if self._secrets is None:
            self._secrets = SecretManager(self.paths.seed, self.profile.host.sm_project, clock=self.clock)
        return self._secrets

    @property
    def remote(self):
        if self._remote is None:
            self._remote = Ssh(self.paths, self.machine, via=self.profile.ssh_via)
        return self._remote

    @contextlib.contextmanager
    def bounded(self, seconds):
        """A run with an overall deadline: every provider call inside it
        takes its credential reads and its timeout from what is left, and
        none starts once nothing is."""
        previous = self._deadline
        self._deadline = self.monotonic() + seconds
        try:
            yield
        finally:
            self._deadline = previous

    def remaining(self):
        return None if self._deadline is None else self._deadline - self.monotonic()

    @contextlib.contextmanager
    def host_lock(self, name):
        """This Mac's lock for one host name, the file `<state>/locks/<name>.lock`
        held exclusively, waited for, across one read-and-replace of that
        host's labels or of its adoption record. Never held across a call to
        the host. A lock that cannot be made or taken (a full disk, a
        directory that cannot be written) is a DriverError, as a failed write
        of what it guards is, never a traceback."""
        path = self.paths.state / "locks" / f"{name}.lock"
        f = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            f = open(path, "a")
            fcntl.flock(f, fcntl.LOCK_EX)
        except OSError as error:
            if f is not None:
                f.close()
            raise DriverError(FAILED, f"this Mac's lock for {name} ({path}) could not be taken "
                                      f"({error.strerror or error}): nothing it guards was written") from None
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()

    def merge_labels(self, entry, labels, drop=()):
        """`entry.client.set_labels(id, labels, merge=True, drop=drop)` under
        host_lock(entry.vm["name"]): the one way the driver merges a server's
        labels, since a merge is a read and a whole replacement, and one that
        read before another's write would put back what that write changed."""
        with self.host_lock(entry.vm["name"]):
            return entry.client.set_labels(entry.vm["id"], labels, merge=True, drop=drop)

    def say(self, line=""):
        print(line, file=self.out, flush=True)

    def warn(self, line):
        print(line, file=self.err, flush=True)

    # --- providers --------------------------------------------------------------------

    def client(self, account, executable=None):
        """The account's provider; exit 7 when it is not usable."""
        if executable is None and account.name in self._clients:
            return self._clients[account.name]
        exe, sha = (executable, None) if executable else provider.usable_executable(self.paths.profile, account)
        client = provider.Client(account, exe, self.secrets, env=self.env, seed_path=self.paths.seed,
                                 timeouts=self.timeouts, warn=self.warn, sha256=sha, budget=self.remaining)
        if executable is None:
            self._clients[account.name] = client
        return client

    def usable(self, quiet=False):
        """Every usable account's client; an unusable one is named on stderr
        and left out (`ls` and the reaper serve the rest)."""
        out = []
        for account in self.profile.accounts.values():
            try:
                out.append((account, self.client(account)))
            except DriverError as error:
                if error.code != UNUSABLE:
                    raise
                if not quiet:
                    self.warn(f"devcloud vm: skipping account {account.name}: {error}")
        return out

    def fleet_of(self, account, client, kinds=("vm",)):
        """The account's labeled servers whose devcloud label is one of
        `kinds` (None: every kind)."""
        return [Entry(account, client, vm) for vm in client.list()
                if kinds is None or vm["labels"].get("devcloud") in kinds]

    def fleet(self, quiet=False, kinds=("vm",), strict=False):
        """`fleet_of` every usable account. A provider whose list fails is
        named and skipped, for what only shows the fleet (`ls`, `find`);
        `strict`, for what counts it against a cap, fails instead: a list
        that failed must not count as no VMs."""
        entries = []
        for account, client in self.usable(quiet=quiet):
            try:
                entries += self.fleet_of(account, client, kinds)
            except DriverError as error:
                if strict:
                    raise DriverError(FAILED, f"account {account.name}'s VMs could not be listed, so the count "
                                              f"cap cannot be counted ({error})") from None
                self.warn(f"devcloud vm: account {account.name}: {error}")
        return entries

    def census(self, kinds=("vm",)):
        """`fleet_of` every configured account, whole or saying where it is
        not: (entries, listed, missing), `listed` the accounts listed in
        full, `missing` (account, "account" | "listing", error) for each one
        that could not be used or whose list failed. Nothing is skipped
        silently, for what must not read a partial fleet as the whole."""
        entries, listed, missing = [], [], []
        for account in self.profile.accounts.values():
            try:
                client = self.client(account)
            except DriverError as error:
                missing.append((account, "account", error))
                continue
            try:
                entries += self.fleet_of(account, client, kinds)
            except DriverError as error:
                missing.append((account, "listing", error))
                continue
            listed.append(account)
        return entries, listed, missing

    def find(self, name):
        for entry in self.fleet(quiet=True):
            if entry.vm["name"] == name:
                return entry
        raise DriverError(FAILED, f"no VM named {name} in any usable account")

    def driver_keys(self):
        """Every driver Mac's public key (the profile's driver-keys/), this
        one's made first when missing."""
        own = self.remote.ensure_key()
        keys = {own.strip()}
        directory = self.paths.profile / "driver-keys"
        if directory.is_dir():
            keys |= {p.read_text().strip() for p in sorted(directory.glob("*.pub")) if p.read_text().strip()}
        return sorted(keys)

    def desk_listing(self):
        """The desk's machines as this driver's enrollment reads them, within
        what a bounded run has left; None when nothing could be read."""
        left = self.remaining()
        if left is not None and left < DESK_MIN:
            return None
        return parse_machines(self.sminos_machines(DESK_TIMEOUT if left is None else min(DESK_TIMEOUT, left)))

    def taken_names(self, servers):
        """Names a new VM must not take: live servers of every account, adoption
        records, tailnet nodes, desk machines."""
        taken = {vm["name"] for vm in servers}
        if self.paths.adopted.is_dir():
            taken |= {p.stem for p in self.paths.adopted.glob("*.json")}
        taken |= {node["name"] for node in self.tailnet()}
        listing = parse_machines(self.sminos_machines(DESK_TIMEOUT))
        taken |= set(listing.names if listing else [])
        return taken

    def user(self):
        user = self.profile.build.get("DEVCLOUD_USER")
        if not user:
            raise DriverError(FAILED, "the profile's build.env lacks DEVCLOUD_USER (the hosts' user)")
        return user

    def delete(self, entry, decided_expires=None, decided_state=None):
        """A server's delete through the provider client's ownership gate
        (§4.3, §6.1): `get` immediately before; refused unless the devcloud
        label is still there and, when given, the lease label and the state
        are still what was decided on. Returns whether the server is gone."""
        def fence(current):
            labels = current["labels"]
            if decided_expires is not None and labels.get("devcloud-expires") != decided_expires:
                return "its lease changed since it was decided on"
            if decided_state is not None and (current["state"] == "running") != (decided_state == "running"):
                return "its state changed since it was decided on"
            return None
        try:
            entry.client.delete(entry.vm["id"], fence=fence)
        except NotOwned as refusal:
            self.warn(f"devcloud vm: {refusal}")
            return False
        self.remote.forget(entry.host.alias)
        return True


# --- the world around the driver ---------------------------------------------------------

def tailnet_nodes():
    """The tailnet's peers as {name, online, tags}; [] when tailscale is not
    there to ask."""
    try:
        done = subprocess.run(["tailscale", "status", "--json"], capture_output=True, timeout=20)
        peers = json.loads(done.stdout).get("Peer") or {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    return [{"name": (p.get("DNSName") or p.get("HostName") or "").split(".")[0] or p.get("HostName", ""),
             "online": bool(p.get("Online")), "tags": p.get("Tags") or []} for p in peers.values()]


def address_is_here(address):
    """Whether an address is one of this machine's: another's cannot be bound."""
    try:
        found = socket.getaddrinfo(address, 22, type=socket.SOCK_DGRAM)
    except (OSError, UnicodeError):
        return False
    for family, kind, proto, _, where in found[:4]:
        with contextlib.suppress(OSError), socket.socket(family, kind, proto) as s:
            s.bind((where[0], 0, *where[2:]))
            return True
    return False


def _sminos(env):
    from shutil import which
    found = which("sminos", path=env.get("PATH"))
    if found:
        return found
    clone = pathlib.Path(env.get("HOME", "~")).expanduser() / (
        ".claude/plugins/marketplaces/doperpowers/sminos/skills/sminos/scripts/sminos")
    return str(clone) if clone.exists() else None


DESK_TIMEOUT = 30
DESK_MIN = 2            # a bounded run with less left asks the desk nothing


@dataclasses.dataclass(frozen=True)
class Machines:
    """`sminos machines` read: the names in its table; whether they are the
    org's directory (an enrolled machine's, rather than its table of itself
    alone); and that directory's age at most, in seconds."""
    names: list
    org: bool
    age: int


_AGE = re.compile(r"^\(the org's directory is (\d+)([smhd]) old")
_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_machines(stdout):
    """The shapes sminos prints (sminos.py, `cmd_machines`, `org_age_line`):
    a line saying the machine is not enrolled or has no org directory yet,
    then a table of itself; or the org's table, then, when the directory is
    older than a minute, its age, rounded down to a unit. None when there is
    no table."""
    lines = (stdout or "").splitlines()
    try:
        header = next(i for i, line in enumerate(lines) if line.split()[:2] == ["MACHINE", "STATE"])
    except StopIteration:
        return None
    names, age = [], 60
    for line in lines[header + 1:]:
        found = _AGE.match(line)
        if found:
            age = (int(found.group(1)) + 1) * _UNIT[found.group(2)]
        elif line.strip() and not line.startswith("("):
            names.append(line.split()[0])
    return Machines(names=names, org=header == 0, age=age)


def run_sminos_machines(env, timeout):
    """`sminos machines`' stdout, or None: no CLI, a failure or the timeout."""
    cli = _sminos(env)
    if not cli:
        return None
    try:
        done = subprocess.run([cli, "machines"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def session_creator(env):
    """(tag, short, project) from one `sminos who --session` address line.
    The unnamed form has no alias# prefix; both carry the project in the
    same parenthesized address, so neither lookup needs a second CLI call.
    """
    session = env.get("CLAUDE_CODE_SESSION_ID")
    cli = _sminos(env)
    if not session or not cli:
        return None, None, None
    try:
        # Each value one `--flag=value` word, as sminos's parser reads it whatever it opens with.
        done = subprocess.run([cli, "who", f"--session={session}"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None, None, None
    # As sminos writes it (`session_address`): the project's name as it is, spaces and parentheses included, then
    # ` on <machine>)`, a machine name holding neither.
    match = re.search(r"^Sminos-Session: (?:[^\n#]+#)?([0-9a-f]{8}) \((.+) on [^\s()]+\)$",
                      done.stdout.strip(), re.MULTILINE)
    if done.returncode != 0 or not match:
        return None, None, None
    short, project = match.groups()
    return f"@{short}", short, project


def creator_project(env, name, thread):
    """The creating session's project as a new host is told it (EN.G1's
    plan, §9): its id where `sminos who --thread <the calling session>`
    answers for that very session, its thread's current one, local, a
    thread that has not ended, with an id the descriptor takes for the key
    (the host's parser: one token, no `(`, `)` or `,`, not opening with
    `-`); else `name`, the project the address line named, as before, where
    the descriptor takes it too, and no project where it does not (a name
    with a space). It never refuses an `up` and never changes the creator."""
    session = env.get("CLAUDE_CODE_SESSION_ID")
    named = name if _descriptor_takes(name) else None
    if not name or not session:
        return named
    try:
        answer = thread(session)
    except DriverError:
        return named
    project = answer.get("project") or {}
    pid = project.get("id")
    if answer.get("session") == session and answer.get("local") is True and answer.get("thread") \
            and answer.get("ended") is False and _descriptor_takes(pid):
        return pid
    return named


def _descriptor_takes(value):
    """Whether a host's parser takes `value` for DEVCLOUD_CREATOR_PROJECT."""
    return isinstance(value, str) and bool(re.fullmatch(r"[^\s(),]+", value)) and not value.startswith("-")


THREAD_TIMEOUT = 30
THREAD_KEYS = {"thread": str, "session": str, "short": str, "alias": str, "opened": str, "state": str,
               "ended": bool, "local": bool, "machine": str}


def sminos_thread(env, name):
    """`sminos who --thread <name>`'s answer, as a dict (EN.G1's plan, §4);
    DriverError(FAILED, …) in `vm owner`'s words when sminos is not found,
    exits non-zero or prints no answer. Only sminos says which thread a
    name is."""
    cli = _sminos(env)
    if not cli:
        raise DriverError(FAILED, "owner: no sminos CLI was found, and only sminos says which thread a name is: "
                                  "nothing was changed")
    try:
        # One `--thread=<name>` word: a name that opens with `-` (`-review`) is the name, not a flag.
        done = subprocess.run([cli, "who", f"--thread={name}"], capture_output=True, text=True, env=env,
                              timeout=THREAD_TIMEOUT)
    except subprocess.TimeoutExpired:
        line = f"no answer within {THREAD_TIMEOUT} s"
    except OSError as error:
        line = f"it could not be run: {error.strerror}"
    else:
        if done.returncode == 2:
            raise DriverError(FAILED, "owner: this machine's sminos does not answer who --thread (it is older than "
                                      "1.53.0): update the sminos plugin; nothing was changed")
        answer = _thread_answer(done.stdout) if done.returncode == 0 else None
        if answer is not None:
            return answer
        said = done.stderr.strip().splitlines()
        line = said[-1] if said else (f"exit {done.returncode}" if done.returncode else "it printed no answer")
    raise DriverError(FAILED, f"owner: sminos names no thread for {name} ({line}): nothing was changed")


def _thread_answer(stdout):
    """§4's one line, held to its shape; None for anything else."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), t) for k, t in THREAD_KEYS.items()):
        return None
    project = data.get("project")
    if project is not None and not (isinstance(project, dict) and all(
            isinstance(project.get(k), str) and project.get(k) for k in ("id", "name"))):
        return None
    return data


def key_in_remote(ctx):
    """Whether this driver's public key is in the configuration repository's
    branch the hosts pull (§8.3): the boot's home step makes root's keys
    equal to that directory, so a key only on this Mac would lock the driver
    out of the host it is making. True, unchecked, when the profile is not a
    checkout of the configuration repository [host] names (a temporary
    profile, wherever it lives)."""
    profile_dir = ctx.paths.profile
    def git(*args, timeout=60):
        return subprocess.run(["git", "-C", str(profile_dir), *args], capture_output=True, text=True,
                              timeout=timeout)
    try:
        top = git("rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return True
        origin = git("config", "--get", "remote.origin.url").stdout.strip()
        if _repo(origin) != _repo(ctx.profile.host.config_repo):
            ctx.warn("devcloud vm: the profile is not a checkout of the configuration repository; its driver keys "
                     "are unchecked")
            return True
        rel = (profile_dir / "driver-keys" / f"{ctx.machine}.pub").resolve().relative_to(
            pathlib.Path(top.stdout.strip()).resolve())
        branch = ctx.profile.host.config_branch
        if git("fetch", "-q", "origin", branch).returncode != 0:
            ctx.warn("devcloud vm: could not fetch the configuration repository; its driver keys are unchecked")
            return True
        remote = git("show", f"FETCH_HEAD:{rel.as_posix()}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return True
    mine = (profile_dir / "driver-keys" / f"{ctx.machine}.pub").read_text().strip()
    return remote.returncode == 0 and remote.stdout.strip() == mine


def _repo(url):
    """A git URL as host/owner/name, so the https and scp forms compare equal."""
    url = url.strip().removesuffix("/").removesuffix(".git")
    url = re.sub(r"^[a-z+]+://(?:[^@/]+@)?", "", url)
    url = re.sub(r"^[^@/]+@([^:/]+):", r"\1/", url)
    return url.lower()
