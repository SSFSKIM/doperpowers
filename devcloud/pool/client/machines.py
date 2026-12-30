"""The commands about the pool's own machines: which it may make (`pool profile`), one more or one less by hand (`up`, `down`),
and the check from outside that nothing is left in a cloud that the record doesn't know (`pool sweep`)."""

import contextlib
import json
import os
import pathlib
import sqlite3
import time
import tomllib

from .. import wire
from .backup import place
from .common import NO_STATUS, REFUSED, ClientError, clock, seconds, session, span
from .run import say
from .show import dump

FILE = "pool.toml"
PROOF_S = 600       # between the machine and the copy that lacks it, and between two looks


def _driver():
    """The person's private profile and the secrets it names, as the VM driver reads them."""
    from driver.context import Context, Paths
    return Context(Paths.from_env(os.environ))


def _profile(path=None):
    from driver.errors import DriverError
    try:
        world = _driver()
        path = pathlib.Path(path or world.paths.profile / FILE)
        said = tomllib.loads(path.read_text())
        secrets = {}

        def secret(name):
            if name not in secrets:
                secrets[name] = world.secrets.access(name).strip()
            return secrets[name]
        accounts = [{"name": a["name"], "provider": a["provider"], "secret": secret(a["secret"]), "vars": a.get("vars") or {}}
                    for a in said.get("account", [])]
        kinds = []
        for k in said.get("kind", []):
            kind = dict(k)
            for name in ("idle", "delete_after", "make_after"):
                if name in kind:
                    kind[name] = seconds(kind[name])
            if "setup" in kind:
                kind["setup"] = (path.parent / kind["setup"]).read_text()
            kinds.append(kind)
        return {"ssh_keys": said.get("ssh_keys", []), "tailnet": secret(said["tailnet_secret"]) if kinds or "tailnet_secret" in said else "", "accounts": accounts,
                "kinds": kinds}
    except FileNotFoundError as error:
        raise ClientError(REFUSED, f"there is no {error.filename}. It says which machines the pool may make; the protocol document "
                                   "(docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md, Phase 2) has its form") from None
    except (OSError, ValueError) as error:
        raise ClientError(REFUSED, f"{path}: {error}") from None
    except KeyError as error:
        raise ClientError(REFUSED, f"{path}: {error} is missing") from None
    except DriverError as error:
        raise ClientError(REFUSED, str(error)) from None


def profile(link, args):
    done = link.call("POST", "/v1/profile", _profile(args.file))
    print(f"the pool may use {', '.join(done['accounts']) or 'no account'} and make: {', '.join(done['kinds']) or 'nothing'}")


def up(link, args):
    if bool(args.machine) == bool(args.kind):
        raise ClientError(REFUSED, "name a machine that is switched off, or --kind for a new one")
    until = args.wait and seconds(args.wait)        # before anything is asked for
    path = f"/v1/machines/{args.machine}/up" if args.machine else f"/v1/kinds/{args.kind}/up"
    machine = link.call("POST", path, {"by": session()})
    if args.wait:
        machine = _until_up(link, machine["name"], time.monotonic() + until)
    if args.json:
        return dump(machine)
    there = args.wait and machine.get("ssh")
    print(f"{machine['name']} " + (f"is up: devcloud ssh {machine['name']}" if there else "is starting; see it come with: devcloud top"))
    return None


def _until_up(link, name, until):
    while True:
        pool = link.call("GET", "/v1/top")
        machine = next((m for m in pool["machines"] if m["name"] == name), {})
        if (machine.get("power") or {}).get("is") == "on" and machine.get("reachable"):
            return machine
        change = next((c for c in reversed(pool.get("changes") or []) if c["machine"] == name), {})
        if machine.get("state") == "gone" or change.get("state") == "failed":
            raise ClientError(NO_STATUS, f"{name} did not come up: {change.get('error') or 'no reason is known'}")
        if time.monotonic() > until:
            raise ClientError(NO_STATUS, f"{name} is not up yet; it goes on starting. Look with: devcloud top")
        time.sleep(3)


def down(link, args):
    link.call("POST", f"/v1/machines/{args.machine}/down", {"how": "delete" if args.delete else "stop", "force": args.force, "by": session()})
    print(f"{args.machine} is {'deleted' if args.delete else 'switched off'} as soon as its runner agrees; see it go with: devcloud top")


# --- from outside --------------------------------------------------------------------------------------------------------


def sweep(link, args, open_account=None, now=None):
    """Works from this Mac's copy of the record, whether the coordinator is there or not. Only a machine that carries the pool's
    labels, was made well before the copy and is not in it, seen so twice, is deleted."""
    from ..coord.cloud import open_account as opened
    from ..coord.fleet import POOL
    open_account, now, at = open_account or opened, now or time.time(), place()
    try:
        with contextlib.closing(sqlite3.connect(f"file:{at / 'record.sqlite'}?mode=ro&immutable=1", uri=True)) as record:
            key, copied = record.execute("SELECT signing_key, copied FROM meta").fetchone()
            known = {name for name, in record.execute("SELECT name FROM machines")}
            recovering = record.execute("SELECT 1 FROM machines WHERE waiting UNION ALL SELECT 1 FROM due_accounts").fetchone()
    except sqlite3.Error as error:
        raise ClientError(REFUSED, f"this machine has no usable copy of the pool's record ({error}). Make one: devcloud pool backup") from None
    if recovering:
        say("the copy is of a coordinator that recovers, so it proves nothing: nothing is done")
        return None
    pool, notes = "p" + wire.digest(key)[:12], at / "strangers.json"
    before = json.loads(notes.read_text()) if notes.exists() else {}
    found, failed = {}, False
    for account in _profile(args.file)["accounts"]:
        cloud = open_account(account["provider"], account["secret"], account["vars"], at / "clouds" / account["name"])
        try:
            there = cloud.list(POOL, pool)
        except Exception as error:
            failed = True
            say(f"{account['name']} did not list its machines ({type(error).__name__}: {error})")
            continue
        for m in there:
            if m.name in known or m.labels.get("devcloud-role") != "worker":
                continue
            if m.made > copied - PROOF_S:
                say(f"{m.name}, made {clock(m.made)}, is not in the copy of {clock(copied)}: too old a copy to tell, so it stays")
                continue
            since = before.get(m.name, now)
            if now - since < PROOF_S:
                found[m.name] = since
                say(f"{m.name}, made {clock(m.made)}, is not in the record; it is deleted if that is still so in {span(PROOF_S)}")
                continue
            try:
                cloud.delete(m.name, m.place)
                say(f"{m.name} is deleted: made {clock(m.made)}, and the record does not know it")
            except Exception as error:
                failed, found[m.name] = True, since
                say(f"{m.name} could not be deleted ({type(error).__name__}: {error})")
    wire.write_durably(notes, found)
    return REFUSED if failed else None
