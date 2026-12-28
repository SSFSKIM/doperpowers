"""The key by which a host made with `vm up --enroll` opens a shell on the
person's Macs (the profile's macs.toml, devcloudlib/macs.py), put on them and
taken off again. The host makes the key; the line on a Mac is authorized.py's,
run there: on this Mac as it is, on another one over the person's own ssh, by
the first of its names.

Who gets a line: only a host this Mac made itself, whose key it read from the
host over its own connection (`let_in`, `up`'s last step, so a creation that
failed before leaves none). Never what a cloud account says of a server: a
label is anyone's to write who holds the account's credential, and would
open the Macs to them.

When it goes: with the server. `forget` takes it off every Mac at the delete.
What that misses (a Mac asleep, a server deleted in the cloud's console, a
driver killed between the two), `tidy` finds: each run of the reaper looks at
this Mac's own lines, and the scheduled one at the other Macs' too, and drops
those whose server is gone. Only the account a line names can say that, and
only by a list that answered: a profile that lacks the account (a temporary
one, or one not synced yet) knows nothing of the host. A look that fails is
made again at the next run, so nobody has to think of it. A line that has not
reached a Mac yet is kept in this Mac's state (`owed`) and brought the same way."""

import json
import pathlib
import shlex
import subprocess
import sys

from devcloudlib import macs as macs_file

from . import hostctl
from .errors import DriverError

PROGRAM = pathlib.Path(__file__).with_name("authorized.py")
LOOK_EVERY = 6 * 3600       # another Mac is looked at this often, though nothing says that it holds a stale line
TIMEOUT = 30
SSH = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ControlMaster=no", "-o", "ControlPath=none",
       "-o", "ClearAllForwardings=yes", "-T")


class NotDone(Exception):
    """A Mac that did not answer, or did not take the change; says why."""


def ask(mac, args, run=subprocess.run):
    """authorized.py's hosts after `args`, at `mac`; None: this Mac."""
    python = ["-I", "-", *args]
    argv = [sys.executable, *python] if mac is None else \
        ["ssh", *SSH, "--", mac.name, shlex.join(["/usr/bin/python3", *python])]
    try:
        done = run(argv, input=PROGRAM.read_bytes(), capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise NotDone("no answer in time") from None
    except OSError as error:
        raise NotDone(error.strerror or str(error)) from None
    said = done.stderr.decode(errors="replace").strip().splitlines()
    if done.returncode == 0:
        try:
            return set(json.loads(done.stdout.decode(errors="replace").strip().splitlines()[-1])["hosts"])
        except (ValueError, KeyError, IndexError, TypeError):
            said = ["its answer is none"]
    raise NotDone(said[-1] if said else f"exit {done.returncode}")


def places(ctx):
    """[(name, Mac or None)] of every Mac: this one, whose file is looked after even where macs.toml does not name it,
    then the others."""
    found = ctx.macs
    here = next((mac for mac in found if ctx.is_here(mac)), None)
    return [(here.name if here else "this Mac", None)] + [(mac.name, mac) for mac in found if mac is not here]


# --- what this Mac remembers of the others ---------------------------------------------------

def _owed(ctx, place):
    return ctx.paths.state / "macs" / place / "owed"


def owed(ctx, place):
    """{host: key} of the lines `place` has yet to be given."""
    folder = _owed(ctx, place)
    return {p.name: p.read_text().strip() for p in folder.iterdir()} if folder.is_dir() else {}


def _owe(ctx, place, host, key):
    folder = _owed(ctx, place)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / host).write_text(key + "\n")


def _settle(ctx, place, host):
    (_owed(ctx, place) / host).unlink(missing_ok=True)


def _looked(ctx, place):
    return ctx.paths.state / "macs" / place / "looked"


def _due(ctx, place):
    try:
        return ctx.clock() - float(_looked(ctx, place).read_text()) >= LOOK_EVERY
    except (OSError, ValueError):
        return True


# --- a host's line --------------------------------------------------------------------------

def line(entry):
    """What a line calls its host."""
    return f"{entry.vm['name']}@{entry.account.name}"


def let_in(ctx, entry):
    """The new host's key put on every Mac, each then tried from the host. DriverError where the host gives no key: there is
    no line anywhere then."""
    host = entry.host
    key = hostctl.macs_key(ctx, host)
    for mac in ctx.macs:
        try:
            ctx.at_mac(None if ctx.is_here(mac) else mac, ["add", line(entry), key])
        except NotDone as error:
            _owe(ctx, mac.name, line(entry), key)
            ctx.say(f"macs      {mac.name} was not given {host.name}'s key ({error}); the next `devcloud vm reap` on this Mac "
                    "tries again")
            continue
        why = hostctl.no_way_to(ctx, host, mac.name)
        ctx.say(f"macs      {mac.name} " + (f"has {host.name}'s key, but ssh to it from there fails: {why}" if why else
                                           f"takes {host.name}'s ssh"))


def forget(ctx, entry, bounded=False):
    """Takes a deleted host's line off every Mac; in a bounded run off this one alone, there being no time for another.
    Returns the note the deletion's line ends with. Never raises: the deletion has happened."""
    left = []
    try:
        for place, mac in places(ctx):
            _settle(ctx, place, line(entry))
            try:
                if mac is not None and bounded:
                    raise NotDone("not tried yet")
                ctx.at_mac(mac, ["drop", line(entry)])
            except NotDone as error:
                _looked(ctx, place).unlink(missing_ok=True)
                left.append(f"{place} ({error})")
        if not left:
            return f"; its key is off {', '.join(mac.name for mac in ctx.macs)}" if ctx.macs else ""
    except (DriverError, OSError) as error:
        left.append(str(error))
    return f"; its key may still be on {', '.join(left)}: the scheduled reaper takes it off"


def tidy(ctx, seen, bounded, tell):
    """Every Mac's lines held against the servers there are, and every line owed brought. `seen`: the servers this run of the
    reaper has just listed and left, as `line` calls them. A bounded run looks at this Mac alone."""
    dropped = False
    for place, mac in places(ctx):
        due = owed(ctx, place)
        if mac is not None and (bounded or not (due or dropped or _due(ctx, place))):
            continue
        try:
            lines, unsure = ctx.at_mac(mac, ["list"]), False
            if due or not lines <= seen:
                # Listed anew, after the look at the lines: a host has its server before its line, so one that is not
                # listed now is gone, and not one that somebody has just made.
                entries, listed, missing = ctx.census()
                alive, listed = {line(e) for e in entries}, {account.name for account in listed}
                unsure = bool({_account(host) for host in lines | set(due)} & {account.name for account, _, _ in missing})
                if not bounded and (strange := sorted(h for h in lines if _account(h) not in ctx.profile.accounts)):
                    ctx.warn(f"devcloud vm reap: {place} has the key of {', '.join(strange)}, of an account this profile does "
                             "not have, so nothing here can tell whether the host still is")
                if gone := sorted(host for host in lines - alive if _account(host) in listed):
                    ctx.at_mac(mac, ["drop", *gone])
                    dropped = True
                    tell(f"took the key of {', '.join(gone)} off {place}: the account has no such server any more")
                for host, key in due.items():
                    if host in alive:
                        ctx.at_mac(mac, ["add", host, key])
                        tell(f"gave {place} the key of {host}")
                    if host in alive or _account(host) in listed:
                        _settle(ctx, place, host)
        except NotDone as error:
            if due or mac is None:
                tell(f"the hosts' keys on {place}: {error}")
            continue
        if mac is not None and not unsure:
            _looked(ctx, place).parent.mkdir(parents=True, exist_ok=True)
            _looked(ctx, place).write_text(f"{ctx.clock()}\n")


def _account(host):
    return host.rpartition("@")[2]
