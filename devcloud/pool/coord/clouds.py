"""Carries out what the record says is to change, and tells it what the clouds say. One thread per account, one for the
decisions; each step reads the record anew, so all of it may be killed at any moment."""

import dataclasses
import json
import math
import pathlib
import shutil
import threading
import time
import traceback

from .. import wire
from . import boot, hosts
from .cloud import No, open_account
from .fleet import CHANGE, KIND, POOL, fail

STEP_S = 5
LIST_S = 60
RATED_S = 6 * 3600      # between two looks at what the kinds cost in their places


class Clouds:
    def __init__(self, store, open_account=open_account, join_key=boot.join_key, clock=time.monotonic):
        self.store, self.open, self.join_key, self.clock = store, open_account, join_key, clock
        self.path = store.path / "clouds.json"
        self.profile, self.open_accounts, self.listed, self.rated = {}, {}, {}, {}
        self.wake = threading.Event()
        self.load()

    # --- the profile: accounts with their secrets, beside the record and in no copy of it ---

    def load(self):
        try:
            self.profile = json.loads(self.path.read_bytes())
        except FileNotFoundError:
            self.profile = {}
        self.open_accounts = {a["name"]: self.open(a["provider"], a["secret"], a.get("vars") or {}, self.store.path / "clouds" / a["name"])
                              for a in self.profile.get("accounts", [])}
        self.store.accounts = frozenset(self.open_accounts)
        # who is paid for each: accounts of one cloud are held to be paid by one bill, unless the profile names another (`billing`)
        self.store.providers = {a["name"]: "/".join(filter(None, (a["provider"], (a.get("vars") or {}).get("billing"))))
                                for a in self.profile.get("accounts", [])}
        hosts.unseen(self.store)

    def set(self, body):
        names = [a["name"] for a in body["accounts"]]
        for kind in body["kinds"]:
            if kind["account"] not in names:
                raise ValueError(f"kind {kind['name']} names the account {kind['account']}, which isn't there")
        if left := self.store.machines_of(set(self.open_accounts) - set(names)):
            fail(409, "account-in-use", f"{', '.join(left)} would be left running with nobody to switch them off: keep their account in the "
                                        "profile until they are gone (devcloud down <machine> --delete).")
        for a in body["accounts"]:
            self.open(a["provider"], a["secret"], a.get("vars") or {}, self.store.path / "clouds" / a["name"])
        # The machines left behind by a profile without kinds still join the tailnet when they are started.
        tailnet = body["tailnet"] or names and self.profile.get("tailnet") or ""
        wire.write_durably(self.path, dict(ssh_keys=body["ssh_keys"], tailnet=tailnet, accounts=body["accounts"]))
        self.path.chmod(0o600)
        self.store.profile(body["kinds"])
        self.rated = {}
        self.load()
        self.wake.set()
        return dict(accounts=names, kinds=[k["name"] for k in body["kinds"]])

    # --- one account ------------------------------------------------------------------------

    def step(self, account):
        """What is due in one account. No exception but the program's own faults."""
        cloud = self.open_accounts[account]
        for change, m in self.store.due(account):
            self.carry_out(cloud, change, m)
        for name, there, place in self.store.look(account):
            try:
                seen = cloud.get(there, place)
            except Exception as error:
                self.unclear(account, f"asked about {name}", error)
                continue
            self.store.seen(name, seen and dataclasses.asdict(seen), place)
        self.rate(account, cloud)
        for name, kind_of in self.store.unpriced(account):
            self.store.priced(name, self.price(cloud, **kind_of))
        if self.clock() - self.listed.get(account, -1e9) >= LIST_S:
            try:
                there = cloud.list(POOL, self.store.pool)
            except Exception as error:
                return self.unclear(account, "listed its machines", error)
            self.listed[account] = self.clock()
            self.store.listed(account, [dataclasses.asdict(s) for s in there])
            try:
                there = cloud.list(*hosts.LABEL)
            except Exception as error:
                return self.unclear(account, "listed the agents' hosts", error)
            hosts.seen(self.store, account, there, {s.name: self.price(cloud, s.type, s.place, s.spot, s.disk_gb, None) for s in there})

    def rate(self, account, cloud):
        """What each kind costs in each of its places, now and then: a cloud's regions differ by more than half."""
        if self.clock() - self.rated.get(account, -math.inf) < RATED_S:
            return
        self.rated[account] = self.clock()
        for k in self.store.kinds_in(account):
            found = {place: self.price(cloud, k["type"], place, bool(k.get("spot")), k.get("disk_gb"), k.get("price"))["on"] for place in k["places"]}
            self.store.rates = {**self.store.rates, k["name"]: {place: on for place, on in found.items() if on is not None}}

    @staticmethod
    def unclear(account, what, error):
        print(f"{account}: {what}: {type(error).__name__}: {error}", flush=True)

    def price(self, cloud, type, place, spot, disk_gb, own):
        """The person's own figure, where the profile has one, else the cloud's."""
        found = own and dict(on=own, off=0, currency="USD") or cloud.price(type, place, spot, disk_gb)
        return dict(found or dict(on=None, off=None, currency=None), stops=cloud.STOPS, hourly=cloud.BILLED_HOURLY)

    def carry_out(self, cloud, change, m):
        c = m["config"]["cloud"]
        name = c["name"]
        what = change["what"]
        try:
            if what in ("stop", "delete"):
                # Nothing is switched off by its name alone.
                there = cloud.get(name, c["place"])
                if there and name.startswith("dcp-") and there.labels.get(POOL) != self.store.pool:
                    return self.store.answered(change, refused="the machine of that name is not this pool's")
                if not self.store.sending(change, c["place"], there and there.power):
                    return
                if there:
                    getattr(cloud, what)(name, c["place"])
                return self.store.answered(change)
            if not self.store.sending(change, c["place"]):
                return
            made_here = name.startswith("dcp-")
            join = {"devcloud-join": self.join_key(self.profile.get("tailnet"))} if made_here and (what == "create" or cloud.METADATA) else None
            if what == "start":
                cloud.start(name, c["place"], join)
                return self.store.answered(change)
            place, spot = change["step"]["offers"][change["step"]["at"]]
            spec = self.store.spec(c["kind"])
            if not spec:
                return self.store.answered(change, refused="the profile no longer has this kind")
            labels = {POOL: self.store.pool, "devcloud-role": "worker", KIND: c["kind"], CHANGE: str(change["id"])}
            script = boot.script(name, self.store.url, self.store.runner_token(m["name"]), self.profile.get("ssh_keys") or [], spec, join["devcloud-join"],
                                 self_stop=cloud.STOPS)      # where a stopped machine costs the same, one that is off is only out of reach
            seen = cloud.create(name, place, spec["type"], spot, spec.get("disk_gb"), spec.get("image"), labels, script, join)
            self.store.answered(change, dataclasses.asdict(seen))
        except No as error:
            self.store.answered(change, refused=f"{error.kind}: {error}")
        except Exception as error:
            self.unclear(name, what, error)
            self.store.answered(change, unclear=f"{type(error).__name__}: {error}"[:300])

    # --- threads ------------------------------------------------------------------------------

    def run(self):
        threading.Thread(target=self.decide, daemon=True).start()
        running = {}
        while True:
            for account in list(self.open_accounts):
                if account not in running or not running[account].is_alive():
                    running[account] = threading.Thread(target=self.attend, args=(account,), daemon=True)
                    running[account].start()
            time.sleep(STEP_S)

    def attend(self, account):
        while account in self.open_accounts:
            try:
                self.step(account)
            except Exception:
                traceback.print_exc()
            time.sleep(STEP_S)

    def short(self):
        """How many bytes the disk of the kept outputs lacks of a tenth free, below which it soon refuses what a full machine sends it."""
        disk = shutil.disk_usage(self.store.kept)
        return max(0, disk.total // 10 - disk.free)

    def decide(self):
        while True:
            try:
                self.store.shape()
                for work in self.store.expired, lambda: self.store.evicted(self.short()):
                    work()
                    for path in self.store.gone.iterdir():
                        path.unlink()
            except Exception:
                traceback.print_exc()
            time.sleep(STEP_S)
