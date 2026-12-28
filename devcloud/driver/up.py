"""`devcloud vm up` (§3): resolve the request, check the caps, name the VM,
compose its descriptor and user-data, create it with its labels, recount,
deliver the seed, wait for the boot, print what was made.

A failure before the server exists leaves nothing; after it, the VM stays
with its lease and labels for `down` or the reaper. A VM starts from its
account's newest image whose recipe hash is current (§7), else from the
provider's Ubuntu by the slow path."""

import dataclasses
import datetime
import re
import secrets
import threading

from devcloudlib import status

from . import caps, compare, compose, hostctl, hostfile, images, macs, names, reaper
from .errors import CAP, FAILED, REFUSED, USAGE, DriverError
from .profile import duration, format_duration

BOOT_WAIT = 15 * 60
SSH_WAIT = 5 * 60
POLL = 10
SHORT = re.compile(r"[0-9a-f]{8}")


@dataclasses.dataclass
class Resolved:
    account: object
    client: object
    location: str
    type: dict
    lifetime: str
    lease: int | None
    disk_gb: int | None
    spot: bool
    confirmed: bool

    @property
    def price(self):
        return price_text(self.type)


def price_text(type_):
    price = type_.get("hourly_price")
    if price is None:
        return "price unknown"
    return f"{price:g} {type_['currency']}/h" if type_.get("currency") else f"{price:g}/h"


def pushed_driver_keys(ctx, verb):
    """The driver keys, once this Mac's is in the configuration repository.
    The boot's home step makes root's keys the repository's driver keys
    (§8.3): one only on this Mac would lock the driver out of the host it
    makes or adopts, once its public port closed. The key is made (and its
    public half written to the profile) first, so the check reads the key
    this Mac will use, not a missing file or a lost key's synced one."""
    keys = ctx.driver_keys()
    if not ctx.key_pushed():
        raise DriverError(FAILED, f"this driver's key (driver-keys/{ctx.machine}.pub in the profile) is not in the "
                                  "configuration repository yet, and a host's boot would replace root's keys "
                                  f"without it: run the configuration sync (~/.claude/sync/sync.sh), then {verb} again")
    return keys


def iso(unix):
    return datetime.datetime.fromtimestamp(unix, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def resolve(ctx, opts, wanted=None):
    """Flags, then the first project's host.toml (`wanted`), then the
    profile's defaults (§3 step 1, §9). The file's type, location and spot
    were chosen for its account (its own, else the default one), so a flag
    naming another account drops them; its disk stays."""
    profile = ctx.profile
    wanted = wanted or hostfile.HostFile(project="", source="")
    account = profile.account(opts.account or wanted.account or profile.default_account)
    bound = account.name == (wanted.account or profile.default_account)
    if not bound and any(v is not None for v in (wanted.type, wanted.location, wanted.spot)):
        ctx.say(f"host.toml of {wanted.project}: its type, location and spot are ignored: they are for account "
                f"{wanted.account or profile.default_account}, and --account names {account.name}")
    if not bound:
        wanted = dataclasses.replace(wanted, type=None, location=None, spot=None)
    client = ctx.client(account)
    spot = bool(opts.spot or wanted.spot)
    if spot and not client.has("spot"):
        why = "" if opts.spot else f" (devenv/host.toml of {wanted.project} asks for spot)"
        raise DriverError(REFUSED, f"provider {account.provider} has no spot capability{why}")
    if opts.keep and opts.ttl:
        raise DriverError(USAGE, "--ttl and --keep exclude each other")
    try:
        lease = None if opts.keep else duration(opts.ttl) if opts.ttl else profile.caps.lease_default
    except ValueError as error:
        raise DriverError(USAGE, f"--ttl: {error}") from None
    lifetime = "keep" if lease is None else "ttl"
    if opts.disk is not None and opts.disk <= 0:
        raise DriverError(USAGE, "--disk must be a positive number of GB")
    disk = opts.disk if opts.disk is not None else wanted.disk_gb
    location = opts.location or wanted.location or account.location
    type_name = opts.type or wanted.type or account.type
    offered = {t["type"]: t for t in client.types(location)}
    type_ = offered.get(type_name)
    if type_ is None:
        raise DriverError(REFUSED, f"{account.provider} offers no type {type_name} in {location}")
    if not type_.get("available"):
        raise DriverError(REFUSED, f"{type_name} is not available in {location} now")
    return Resolved(account=account, client=client, location=location, type=type_, lifetime=lifetime, lease=lease,
                    disk_gb=disk, spot=spot, confirmed=bool(opts.confirmed))


def verdict(ctx, r, servers):
    request = caps.Request(type=r.type["type"], vcpus=r.type["vcpus"], type_disk_gb=r.type["disk_gb"],
                           disk_gb=r.disk_gb, confirmed=r.confirmed)
    return caps.check(request, ctx.profile.caps, alive=len(caps.unconfirmed(servers)))


def describe(r):
    t = r.type
    lifetime = f"ttl {format_duration(r.lease)}" if r.lifetime == "ttl" else "keep"
    disk = f", {r.disk_gb} GB requested" if r.disk_gb else ""
    return (f"account   {r.account.name} ({r.account.provider})  location {r.location}  type {t['type']} "
            f"({t['vcpus']} vCPU, {t.get('memory_gb', '?')} GB, {t['disk_gb']} GB disk{disk})  lifetime {lifetime}"
            f"{'  spot' if r.spot else ''}  price {r.price}")


def asked(ctx, opts):
    """`--enroll` and `--expect-creator` (EN.G1's plan, §9), before the
    reaper's run and any call to a provider, under --dry-run too: the
    projects the host is made with (the MAWS project appended where
    enrollment needs it), or a DriverError with nothing made."""
    projects = list(opts.project or [])
    expected = opts.expect_creator
    if expected is not None and not SHORT.fullmatch(expected):
        raise DriverError(USAGE, f"--expect-creator takes a session's short id (eight hex digits): {expected}")
    if opts.enroll and not compose.provisions(ctx.profile, projects):
        if not ctx.profile.maws_secret:
            raise DriverError(REFUSED, "--enroll: the profile's [desk] names no provisioning (provisioning_secret_v2 "
                                       "with delegation_id), so a host it makes cannot join the org: nothing was made")
        # After those named, so the first project's host.toml still governs.
        projects.append(compose.MAWS_PROJECT)
        ctx.say("enroll    the MAWS project is added: its setup installs the endpoint this host enrolls with")
    if expected is not None:
        _, short = ctx.creator()
        if short is None:
            raise DriverError(FAILED, f"--expect-creator: the caller expects @{expected} as this host's creator, and "
                                      "devcloud read no creating session here (sminos who --session gave it no "
                                      "address it reads): nothing was made")
        if short != expected:
            raise DriverError(FAILED, f"--expect-creator: the caller expects @{expected} as this host's creator, and "
                                      f"devcloud read @{short}: nothing was made")
    if opts.enroll:
        if ctx.macs:
            ctx.user()      # who holds the host's key on it: a build.env that lacks the user is refused here
        ctx.say("macs      " + (f"{', '.join(mac.name for mac in ctx.macs)}: the host gets a key that opens a shell there, "
                                "until it is deleted" if ctx.macs else
                                "none: the profile has no macs.toml, so a session could not move back from this host"))
    return projects


def run(ctx, opts):
    begun = ctx.clock()
    label = names.check_label(opts.label or "vm")
    projects = asked(ctx, opts)
    provisions = compose.provisions(ctx.profile, projects)
    # A project's file is checked before anything runs: a bad one is exit 2 with nothing done.
    wanted = hostfile.governing(ctx, projects)
    if wanted is not None:
        ctx.say(f"host.toml of {wanted.project}, read from {wanted.source}")
    if not opts.dry_run:
        try:
            reaper.run(ctx, bounded=True)
        except DriverError as error:
            ctx.warn(f"devcloud vm up: the reaper's run before up: {error}")
    r = resolve(ctx, opts, wanted)
    # Every usable account's list must answer: one that failed is not zero VMs.
    servers = [e.vm for e in ctx.fleet(quiet=True, kinds=None, strict=True)]
    v = verdict(ctx, r, servers)
    ctx.say(describe(r))
    ctx.say(f"caps      {v.line}")
    if v.refusal:
        raise DriverError(CAP, v.refusal)
    if opts.dry_run:
        return 0

    started = ctx.clock()
    setup = Setup(ctx)
    keys = pushed_driver_keys(ctx, "up")
    name = names.draw(label, ctx.taken_names(servers), ctx.token_hex, ctx.profile.name_prefix)
    tag, short = ctx.creator()
    expires = int(started) + r.lease if r.lifetime == "ttl" else None
    moves = secrets.token_hex(16) if opts.enroll and ctx.macs else None
    metadata_seed = r.client.has("metadata_seed")
    if metadata_seed and not r.client.has("user_data"):
        raise DriverError(REFUSED, f"provider {r.client.name} has metadata_seed without user_data: nothing could "
                                   "start its first boot")
    desc = compose.descriptor(name=name, profile=ctx.profile, projects=projects, expires=expires,
                              creator=tag, spot=r.spot, seed="gce-metadata" if metadata_seed else "file",
                              created=int(started), hourly_price=r.type.get("hourly_price"),
                              currency=r.type.get("currency"), creator_project=ctx.creator_project(),
                              timezone=ctx.timezone(), moves=moves)
    enroll = "key" if provisions else None
    recipe = compose.recipe_hash(ctx.plugin)
    labels = compose.labels(kind="vm", lifetime=r.lifetime, expires=expires, by=ctx.machine, creator=short,
                            recipe=recipe, confirmed=r.confirmed, enroll=enroll,
                            test_run=ctx.env.get("DEVCLOUD_TEST_RUN"))
    image = (images.current(r.client.images(), recipe, arch=r.type.get("architecture")) if r.client.has("images")
             else None)
    if metadata_seed:
        # No seed to deliver and no SSH before the tailnet: cloud-init does the
        # first boot, carrying the recipe on the slow path (§3 step 4).
        user_data = compose.boot_user_data(desc, keys, None if image else compose.recipe_archive(ctx.plugin),
                                           ctx.profile.build)
    else:
        user_data = compose.user_data(desc, keys) if r.client.has("user_data") else None
    vm = r.client.create({"name": name, "type": r.type["type"], "location": r.location,
                          "image": image["id"] if image else None, "labels": labels, "ssh_public_keys": keys,
                          "user_data": user_data, "disk_gb": r.disk_gb, "spot": r.spot})
    made_from = f"{image['name']} (id {image['id']})" if image else "built from base, slow path"
    ctx.say(f"created   {name} (id {vm['id']}) from " + (f"image {made_from}" if image else "base, slow path"))
    from .context import Entry
    entry = Entry(r.account, r.client, vm)
    recount(ctx, entry, r)

    host = entry.host
    if not metadata_seed:
        address = host.public or hostctl.public_address(ctx, entry)
        hostctl.wait_ssh(ctx, address, host.alias, ctx.clock() + SSH_WAIT)
        if user_data is None:
            hostctl.stage(ctx, address, host.alias, desc)
        hostctl.wait_cloud_init(ctx, address, host.alias)
        if image is None:
            ctx.say(f"setup     {name}: setup.sh from the plugin's recipe")
            hostctl.install_recipe(ctx, address, host.alias, ctx.profile.build)
        hostctl.deliver_seed(ctx, address, host.alias)
        hostctl.start_boot(ctx, address, host.alias)
    else:
        address = None
    leased = expires is not None
    booted = wait_boot(ctx, host, address, started + BOOT_WAIT, leased)
    maws = next((s for s in booted.get("steps", []) if s["name"] == "maws"), None)
    if maws is not None and maws["state"] == "deferred":
        ctx.say(f"maws      deferred: {maws['detail']}")
    if opts.enroll and (maws is None or maws["state"] not in ("ok", "deferred")):
        # What --enroll asked for will not happen: the host retries only a deferred provisioning.
        state = f"maws {maws['state']}: {maws['detail']}" if maws is not None else "no maws step"
        raise DriverError(FAILED, f"--enroll: the boot of {name} skipped the provisioning it enrolls with ({state}), "
                                  f"so it will not join the org; {kept(name, leased)}")
    if moves:
        # Last of all that can fail: a creation that stops before this leaves nothing on the Macs.
        try:
            macs.let_in(ctx, entry, moves)
        except DriverError as error:
            raise DriverError(error.code, f"--enroll: {error}; {kept(name, leased)}") from None
    elapsed = int(ctx.clock() - begun)
    ctx.say(f"{name}  ready in {elapsed // 60}m{elapsed % 60:02d}s")
    ctx.say(f"  provider  {r.client.name}  location {r.location}  type {r.type['type']}")
    ctx.say(f"  tailnet   {name}")
    ctx.say(f"  lease     " + (f"ends {iso(expires)} (in {format_duration(r.lease)})" if expires else "none (keep)"))
    ctx.say(f"  price     {r.price}")
    ctx.say(f"  image     {made_from}")
    setup.say(host)
    return 0


class Setup:
    """The comparison `up` ends with. This Mac's half takes a session's start,
    a minute on a busy Mac, so it runs while the host boots; whatever goes
    wrong with either half is said, and never `up`'s failure."""

    def __init__(self, ctx):
        self.ctx, self.mac, self.error = ctx, None, None
        self.thread = threading.Thread(target=self._here, daemon=True)
        self.thread.start()

    def _here(self):
        try:
            self.mac = self.ctx.setup_here()
        except Exception as error:
            self.error = error

    def say(self, host):
        try:
            self.thread.join(compare.WAIT)
            if self.mac is None:
                raise self.error or DriverError(FAILED, "this Mac's session has not started")
            verdict = compare.judge(self.mac, compare.there(self.ctx, host), compare.read(self.ctx.paths.profile))
        except Exception as error:
            self.ctx.say(f"setup     not compared with this Mac's: {error} (devcloud vm compare {host.name})")
            return
        for line in compare.lines(verdict, whole=False):
            self.ctx.say(line)


def recount(ctx, entry, r):
    """§2: two drivers racing past the count would make one too many; the
    newest unconfirmed VM above the cap, when it is this one, goes."""
    if r.confirmed:
        return
    try:
        counted = caps.unconfirmed([e.vm for e in ctx.fleet(quiet=True, strict=True)])
    except DriverError as error:
        # A recount that cannot be made cannot show this VM is within the cap.
        gone = ctx.delete(entry)
        raise DriverError(FAILED, f"the recount after the create failed: {error}; "
                                  + (f"deleted {entry.vm['name']}" if gone else
                                     f"{entry.vm['name']} could not be deleted: down it, or the reaper will")) from None
    cap = ctx.profile.caps.unconfirmed
    if len(counted) <= cap:
        return
    newest = max(counted, key=lambda vm: (vm["created"], vm["id"]))
    if newest["id"] != entry.vm["id"] or newest["name"] != entry.vm["name"]:
        return
    over = (f"over the count cap ({len(counted)} unconfirmed alive after the create, cap {cap}: another driver "
            "created one meanwhile)")
    name = entry.vm["name"]
    if not ctx.delete(entry):
        # Its delete was refused (the ownership gate): it stays, and is never said deleted.
        raise DriverError(CAP, f"{over}; {name} could not be deleted, so {kept(name, r.lifetime == 'ttl')}, over the "
                               "cap: ask the person whether it stays")
    raise DriverError(CAP, f"{over}; deleted {name}: ask the person, then pass --confirmed")


def kept(name, leased):
    """What a failure after the create says of the VM it leaves: a lease
    bounds it only where it has one (a VM made with --keep has none)."""
    return f"the VM {name} is kept for inspection, " + (
        "its lease bounds it" if leased else f"with no lease: devcloud vm down {name} removes it")


def wait_boot(ctx, host, address, deadline, leased=True):
    """§3 step 8: over the public address until the tailnet attach step is
    ok, then over the tailnet; a failed step prints the status and exits 1."""
    attached = address is None
    while True:
        answer = None
        for target in ([host.name] if attached else [address, host.name]):
            answer = hostctl.progress(ctx, target, host.alias)
            if answer is not None:
                break
        if answer is not None:
            data, unit = answer
            steps = data.get("steps", [])
            states = {s["name"]: s["state"] for s in steps}
            if states.get("tailnet-attach") == "ok":
                attached = True
            failed = [s for s in steps if s["state"] == "failed"]
            if unit != "activating" and (failed or len(states) == len(status.STEPS)):
                if failed:
                    ctx.warn(status.render(data).rstrip())
                    raise DriverError(FAILED, f"the boot failed at step {failed[0]['name']} ({failed[0]['detail']}); "
                                              f"{kept(host.name, leased)}")
                return data
            if unit == "failed":
                raise DriverError(FAILED, f"devcloud-boot.service failed on {host.name} with no step recorded as "
                                          "failed (journalctl -u devcloud-boot there); the VM is kept for inspection")
        if ctx.clock() >= deadline:
            where = ("" if answer is not None or address is not None else
                     f"; it never answered over the tailnet, so its first boot may have failed before the boot "
                     f"started: see {compose.FIRST_BOOT_LOG} on it, through the provider's serial console")
            raise DriverError(FAILED, f"the boot of {host.name} did not finish within 15 minutes{where}; "
                                      f"{kept(host.name, leased)}")
        ctx.sleep(POLL)
