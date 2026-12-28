"""The key by which a host made with `vm up --enroll` opens a shell on the
person's Macs (the profile's macs.toml, devcloudlib/macs.py), put on them and
taken off again. The host makes the key; the line on a Mac is authorized.py's,
run there: on this Mac as it is, on another one over the person's own ssh, by
the first of its names.

Who gets a line: only a host this Mac made itself, once it has booted, whose key
came back with the word that `up` drew for that server alone (`let_in`).
Never what a cloud account says of a server: a label is anyone's to write who
holds the account's credential, and would open the Macs to them. Every Mac is
noted as owed the line before the first one gets it, so an `up` that is killed
between two Macs is finished by the reaper, or by the server's deletion.

When it goes: with the server. `forget` takes it off every Mac at the delete of
a host that carries the label MARK, which `let_in` sets before the first line is
written: a host that never got one costs no Mac a visit. What that misses (a Mac
asleep, a server deleted in the cloud's console, a driver killed between the
two, a label lost), `tidy` finds: each run of the reaper looks at this Mac's own
lines, and the scheduled one at the other Macs' too, and drops those whose
server is gone. Only the account a line names can say that, and only by a list
that answered: a profile that lacks the account (a temporary one, or one not
synced yet) knows nothing of the host.

Another Mac is left alone for LOOK_EVERY after a look, which is a pass there
that succeeded and left nothing to do. As soon as a line has to go anywhere, no
Mac's earlier look counts any more, and that is noted before the line goes, since
it may be the last sign of it here. So whatever cuts the cleaning short (a Mac
asleep, a bounded run, a kill), the scheduled runs try until it is done, and
nobody has to think of it."""

import contextlib
import json
import pathlib
import re
import shlex
import subprocess
import sys

from devcloudlib import macs as macs_file
from devcloudlib.proc import write_file

from . import authorized, hostctl
from .errors import FAILED, DriverError

PROGRAM = pathlib.Path(authorized.__file__)
MARK = "devcloud-macs"      # the label of a host whose lines are on the Macs, or about to be
LOOK_EVERY = 6 * 3600       # another Mac is looked at this often, though nothing says that it holds a stale line
TRY_EVERY = 600             # a bounded run brings another Mac what it is owed, but tries one that is asleep this often
TIMEOUT = 90                # a Mac at a load of 230 took up to 41 s to let an ssh in
MIN_LEFT = 2                # a bounded run with less left asks no Mac
SSH = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=60", "-o", "ControlMaster=no", "-o", "ControlPath=none",
       "-o", "ClearAllForwardings=yes", "-T")
UNNAMED = "this Mac"


class NotDone(Exception):
    """A Mac that did not answer, or did not take the change; says why."""


def ask(mac, args, run=subprocess.run, within=None):
    """authorized.py's hosts after `args`, at `mac`; None: this Mac. `within`: the seconds a bounded run has left."""
    if within is not None and within < MIN_LEFT:
        raise NotDone("the bounded run's time is spent")
    python = ["-I", "-", *args]
    argv = [sys.executable, *python] if mac is None else \
        ["ssh", *SSH, "--", mac.name, shlex.join(["/usr/bin/python3", *python])]
    try:
        done = run(argv, input=PROGRAM.read_bytes(), capture_output=True, timeout=min(TIMEOUT, within or TIMEOUT))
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
    """[(name, Mac or None)] of every Mac: this one, whose file is looked after even where macs.toml does not name it or does
    not read, then the others."""
    try:
        found = ctx.macs
    except DriverError as error:
        ctx.warn(f"devcloud vm: {error}: the hosts' keys are looked after on this Mac alone")
        found = ()
    here = next((mac for mac in found if ctx.is_here(mac)), None)
    return [(here.name if here else UNNAMED, None)] + [(mac.name, mac) for mac in found if mac is not here]


def line(entry):
    """What a line calls its host: the account can tell that the server is gone, and the id tells it from a later one of
    the same name."""
    return f"{entry.vm['name']}@{entry.account.name}.{entry.vm['id']}"


def _account(host):
    return host.rpartition("@")[2].partition(".")[0]


# --- what this Mac remembers of each: the lines it is owed, when it was last looked at and tried ----------

def _state(ctx, place, *names):
    return ctx.paths.state.joinpath("macs", place, *names)


def owed(ctx, place):
    """{host: key} of the lines `place` has yet to be given. Another run may be taking them away meanwhile."""
    found, folder = {}, _state(ctx, place, "owed")
    for path in folder.iterdir() if folder.is_dir() else ():
        with contextlib.suppress(FileNotFoundError):
            key = path.read_text().strip()
            if re.fullmatch(authorized.HOST, path.name) and re.fullmatch(authorized.KEY, key):
                found[path.name] = key
    return found


def _owe(ctx, place, host, key):
    write_file(_state(ctx, place, "owed", host), key + "\n")


def _settle(ctx, place, host):
    _state(ctx, place, "owed", host).unlink(missing_ok=True)


def _stamp(ctx, place, what):
    write_file(_state(ctx, place, what), f"{ctx.clock()}\n")


def _since(ctx, place, what):
    try:
        return ctx.clock() - float(_state(ctx, place, what).read_text())
    except (OSError, ValueError):
        return float("inf")


def _look_soon(ctx, *spots):
    for place in spots:
        _state(ctx, place, "looked").unlink(missing_ok=True)


# --- a host's line --------------------------------------------------------------------------

def let_in(ctx, entry, word):
    """The new host's key put on every Mac, each then tried from the host. DriverError where the host gives no key, or it
    cannot be marked, or this Mac cannot note where the key goes: no Mac has a line then."""
    host, name = entry.host, line(entry)
    key = hostctl.macs_key(ctx, host, word)
    try:
        ctx.merge_labels(entry, {MARK: "1"})
    except DriverError as error:
        raise DriverError(error.code, f"{host.name} could not be marked as a host whose key is on the Macs ({error}), so none "
                                      "was given it") from None
    try:
        for mac in ctx.macs:
            _owe(ctx, mac.name, name, key)
    except OSError as error:
        for mac in ctx.macs:
            with contextlib.suppress(OSError):
                _settle(ctx, mac.name, name)
        raise DriverError(FAILED, f"this Mac could not note which Macs {host.name}'s key goes to ({error}), so none was given "
                                  "it") from None
    for mac in ctx.macs:
        here = ctx.is_here(mac)
        try:
            ctx.at_mac(None if here else mac, ["add", name, key])
        except NotDone as error:
            ctx.say(f"macs      {mac.name} was not given {host.name}'s key ({error}); the reaper's runs on this Mac try again")
            continue
        _settle(ctx, mac.name, name)
        _look_soon(ctx, mac.name)       # the host may have been deleted from elsewhere just before
        why = hostctl.no_way_to(ctx, host, mac.name)
        ctx.say(f"macs      {mac.name} " + (f"has {host.name}'s key, but ssh to it from there fails: {why}" if why else
                                           f"takes {host.name}'s ssh"))


def forget(ctx, entry, bounded=False):
    """Takes a deleted host's line off every Mac, if it was given any (MARK); in a bounded run off this one alone, there being
    no time for another. Returns the note the deletion's line ends with. Never raises: the deletion has happened."""
    if MARK not in entry.vm["labels"]:
        return ""
    named, left = [], []
    try:
        spots = places(ctx)
        for place, _ in spots:
            _settle(ctx, place, line(entry))
            _look_soon(ctx, place)
        for place, mac in spots:
            named += [place] if place != UNNAMED else []
            try:
                if mac is not None and bounded:
                    raise NotDone("not tried yet")
                ctx.at_mac(mac, ["drop", line(entry)])
            except NotDone as error:
                left.append(f"{place} ({error})")
    except OSError as error:
        left.append(str(error))
    if left:
        return f"; its key may still be on {', '.join(left)}: the scheduled reaper takes it off"
    return f"; its key is off {', '.join(named)}" if named else ""


def tidy(ctx, seen, bounded, tell):
    """Every Mac's lines held against the servers there are, and every line owed brought. `seen`: the servers this run of the
    reaper has just listed and left, as `line` calls them. A bounded run goes to another Mac only with a line it is owed."""
    spots = places(ctx)
    for place, mac in spots:
        due = owed(ctx, place)
        if mac is not None:
            if not (due and _since(ctx, place, "tried") >= TRY_EVERY if bounded else
                    due or _since(ctx, place, "looked") >= LOOK_EVERY):
                continue
            _stamp(ctx, place, "tried")
            _look_soon(ctx, place)      # until this pass is done
        try:
            lines, settled = ctx.at_mac(mac, ["list"]), not due
            # `seen` may be minutes old. This Mac is looked at in every run; a look at another has to hold for hours.
            if due or not lines <= (seen if mac is None else set()):
                # Listed anew, after the look at the lines: a host has its server before its line, so one that is not
                # listed now is gone, and not one that somebody has just made.
                entries, listed, missing = ctx.census()
                alive, listed = {line(e) for e in entries}, {account.name for account in listed}
                settled &= not {_account(host) for host in lines} & {account.name for account, _, _ in missing}
                if not bounded and (strange := sorted(h for h in lines if _account(h) not in ctx.profile.accounts)):
                    ctx.warn(f"devcloud vm reap: {place} has the key of {', '.join(strange)}, of an account this profile does "
                             "not have, so nothing here can tell whether the host still is")
                if gone := sorted(host for host in lines - alive if _account(host) in listed):
                    _look_soon(ctx, *(other for other, _ in spots))
                    ctx.at_mac(mac, ["drop", *gone])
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
        # After a line was brought the next run looks again: its host may have been deleted since the list above.
        if mac is not None and settled:
            _stamp(ctx, place, "looked")
