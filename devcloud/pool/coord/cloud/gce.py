"""Google Compute Engine. The secret is a service account's key (its JSON text); `vars`: `project` (the key's own if absent),
`network`, `subnetwork` (a name or a path), `tags` (network tags: a list, or a string with commas).

An answer to an insert or a start says only that an operation has begun. Whether it came to anything, a stockout above all, is in
the operation's end, and until then the instance can be read as PROVISIONING. So `create` and `start` wait for the end, and look
first for an operation that an earlier call, or an earlier life of the coordinator, has left under way.

What keeps a repeated create from making a second machine is the name, unique in its zone: a second insert answers 409. A
`requestId` goes with it for the one case the name leaves open, an insert that was lost on its way and arrives after a later one
has failed. Google answers a known id with the operation it began before, so an id made of the name alone would answer a create
repeated on purpose with the failure of the last one, for good. The id is therefore made of what is asked for (not of `user_data`
and `metadata`, whose one-time keys a caller may make anew) and of the last insert of that name that has ended: it stays the same
while the outcome is unclear, and is new once the cloud has said that it failed."""

import base64
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import uuid

from . import CALL_S, Clock, No, NotKnown, PriceList, Seen, request, unix, words

UBUNTU = dict(X86_64="ubuntu-2404-lts-amd64", ARM64="ubuntu-2404-lts-arm64")
ARM = ("t2a", "c4a", "n4a", "a4x", "a4x-max")       # where a type doesn't name its architecture
POWER = dict(PENDING="starting", PROVISIONING="starting", STAGING="starting", REPAIRING="starting", RUNNING="on",
             PENDING_STOP="stopping", STOPPING="stopping", SUSPENDING="suspended", DEPROVISIONING="stopping",
             STOPPED="off", TERMINATED="off", SUSPENDED="suspended")       # suspended is not off: what ran goes on when it is resumed
MONTH_H = 730           # Google's month in its prices
COMPUTE = "services/6F81-5844-456A"         # Compute Engine in the billing catalog
SHARED = {"e2-micro": 0.25, "e2-small": 0.5, "e2-medium": 1}      # the processors a shared-core type is billed for
# An accelerator, as the machine type names it and as the catalog does.
CARDS = {"nvidia-l4": ("L4",), "nvidia-tesla-a100": ("A100",), "nvidia-a100-80gb": ("A100 80GB",), "nvidia-h100-80gb": ("H100 80GB",),
         "nvidia-h100-mega-80gb": ("H100 80GB Mega", "H100 Mega 80GB", "H100 80GB Plus"), "nvidia-h200-141gb": ("H200 141GB",),
         "nvidia-b200": ("B200",), "nvidia-rtx-pro-6000": ("RTX 6000 96GB",)}


def last(path):
    return path.rsplit("/", 1)[-1]


def family(type):
    return "n1" if type.startswith("custom-") else type.split("-", 1)[0]


def codes_of(errors):
    """Google's reasons in one spelling: `quotaExceeded` in an answer is `QUOTA_EXCEEDED` in an operation."""
    found = set()
    for error in errors:
        for key in ("reason", "code", "status"):
            if isinstance(error.get(key), str):
                found.add(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", error[key]).upper())
    return found


def refusal(codes, text):
    """The kind of `No` that Google's own words make, whatever the status they came with; None if they don't."""
    if any("RESOURCE_POOL_EXHAUSTED" in code for code in codes) or "POOL_CAPACITY_INSUFFICIENT" in codes \
            or "does not have enough resources available" in text:
        return "unavailable"
    if any(code.endswith("QUOTA_EXCEEDED") for code in codes) and not text.startswith("Quota exceeded for quota metric"):
        return "quota"          # the other wording is the API's own rate limit
    if any(code.startswith("BILLING_") for code in codes) or "requires billing to be enabled" in text:
        return "unpaid"
    if "LIMIT_EXCEEDED" in codes:
        return "limit"
    if re.search(r"machine ?type.*(does not exist|not supported|not available) in (the )?zone|resource\.machineType", text, re.I):
        return "unavailable"    # this zone hasn't the type; the next may
    return None


class Gce:
    API = "https://compute.googleapis.com/compute/v1"
    BILLING = "https://cloudbilling.googleapis.com/v1"
    STOPS = True
    BILLED_HOURLY = False
    METADATA = True
    call_s, step_s = CALL_S, 1

    def __init__(self, secret, vars, state_dir):
        key = None
        try:
            key = json.loads(secret)
            self._email, self._key, self._token_uri = key["client_email"], key["private_key"], key["token_uri"]
            self.project = vars.get("project") or key["project_id"]
        except (ValueError, LookupError, TypeError):
            key = None
        if key is None:         # raised out here: the exception above holds the key's text
            raise ValueError("the secret is not a service account's key")
        self.vars = vars
        self._token, self._until, self.lock = None, 0, threading.Lock()
        self.types = {}
        self.prices = PriceList(state_dir, "prices-gce.json", self.read_prices)

    # --- asking

    def token(self, clock):
        with self.lock:
            if self._token is None or time.time() > self._until:
                now = int(time.time())
                claims = dict(iss=self._email, scope="https://www.googleapis.com/auth/cloud-platform", aud=self._token_uri,
                              iat=now - 30, exp=now + 3000)
                parts = [base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=") for part in (dict(alg="RS256", typ="JWT"), claims)]
                unsigned = b".".join(parts)
                signed = unsigned + b"." + base64.urlsafe_b64encode(self.sign(unsigned)).rstrip(b"=")
                form = urllib.parse.urlencode(dict(grant_type="urn:ietf:params:oauth:grant-type:jwt-bearer", assertion=signed.decode()))
                status, answer = request(clock, "POST", self._token_uri, {"Content-Type": "application/x-www-form-urlencoded"}, form.encode())
                if status != 200 or not isinstance(answer.get("access_token"), str):
                    raise NotKnown(words(f"Google gives the service account no token: {answer.get('error')} {answer.get('error_description', '')}"))
                self._token, self._until = answer["access_token"], now + int(answer.get("expires_in", 3600)) - 300
            return self._token

    def sign(self, data):
        """RS256. The key goes to openssl through a pipe, and is in no file and no argument."""
        reader, writer = os.pipe()
        try:
            with open(writer, "wb") as pipe:
                pipe.write(self._key.encode())          # far under what a pipe holds
            done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", f"/dev/fd/{reader}"], input=data, capture_output=True,
                                  pass_fds=(reader,), timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            raise NotKnown(f"openssl can't sign ({type(e).__name__})") from None
        finally:
            os.close(reader)
        if done.returncode or not done.stdout:
            raise NotKnown("openssl can't sign with the service account's key")
        return done.stdout

    def ask(self, clock, method, url, body=None, **query):
        url = (url if url.startswith("http") else f"{self.API}/projects/{self.project}/{url}") \
            + (f"?{urllib.parse.urlencode(query)}" if query else "")
        data = None if body is None else json.dumps(body).encode()
        for again in (True, False):
            headers = {"Authorization": f"Bearer {self.token(clock)}", "Accept": "application/json", "Content-Type": "application/json"}
            status, answer = request(clock, method, url, headers, data)
            if status != 401 or not again:
                return status, answer
            with self.lock:
                self._token = None      # it did nothing, and a token can be withdrawn before its time

    def error(self, status, answer):
        """What an answer that is no success says: `No` if it is a refusal, else `NotKnown`."""
        error = answer.get("error")
        error = error if isinstance(error, dict) else {}
        details = [e for key in ("errors", "details") for e in error.get(key) or [] if isinstance(e, dict)]
        codes, message = codes_of([error, *details]), str(error.get("message") or "")
        text = words(f"Google: {message or 'no reason given'} ({status})", self._token)
        kind = refusal(codes, message)
        if kind is None and (not error or status in (401, 408, 409, 429) or status >= 500 or status < 400
                             or any("RATE" in code.split("_") or "NOT_READY" in code for code in codes)
                             or message.startswith("Quota exceeded for quota metric")):
            return NotKnown(text)
        return No(kind or "invalid", text)

    def read(self, clock, url, **query):
        """A GET. Nothing about a machine follows from a refusal to read."""
        status, answer = self.ask(clock, "GET", url, **query)
        if status != 200:
            raise NotKnown(str(self.error(status, answer)))
        return answer

    def pages(self, clock, url, **query):
        """Every page of a list, or an exception."""
        token, before = None, set()
        while True:
            answer = self.read(clock, url, **query, maxResults=500, returnPartialSuccess="false", **(dict(pageToken=token) if token else {}))
            self.whole(answer)
            yield answer
            token = answer.get("nextPageToken")
            if not token:
                return
            if token in before:
                raise NotKnown("Google: a list that leads back to itself")
            before.add(token)

    def whole(self, part):
        """A list, or one zone's share of it, must not say that something is missing."""
        warning = part.get("warning") or {}
        if part.get("unreachables") or warning.get("code", "NO_RESULTS_ON_PAGE") != "NO_RESULTS_ON_PAGE":
            raise NotKnown(words(f"Google: a list cut short ({warning.get('code') or 'a zone did not answer'})"))

    # --- machines and operations

    def machine(self, clock, place, name):
        """The instance as Google describes it, or None on its word."""
        status, answer = self.ask(clock, "GET", f"zones/{place}/instances/{name}")
        if status == 200:
            return answer
        error = answer.get("error")
        if status == 404 and isinstance(error, dict):
            # A project or a zone that isn't there is a 404 too, and says nothing of the machine.
            missing = re.search(r"'([^']*)' was not found", str(error.get("message")))
            if missing and last(missing[1]) == name and "/instances/" in missing[1]:
                return None
        raise NotKnown(str(self.error(status, answer)))

    def operations(self, clock, place, name):
        """What has been asked of the instances of that name, the latest last. Google keeps an ended one for some weeks."""
        found = []
        for page in self.pages(clock, f"zones/{place}/operations", filter=f'targetLink eq ".*/zones/{place}/instances/{name}"'):
            found += page.get("items") or []
        try:
            found = [o for o in found if o["targetLink"].endswith(f"/zones/{place}/instances/{name}")]
            return sorted(found, key=lambda o: (unix(o["insertTime"]), int(o["id"])))
        except (LookupError, TypeError, ValueError, AttributeError):
            raise NotKnown("Google: an operation that can't be read") from None

    def look(self, clock, place, name):
        """The machine, or None if Google has none and is not about to make it."""
        there = self.machine(clock, place, name)
        if there is None and any(o["status"] != "DONE" and last_word(o) == "insert" for o in self.operations(clock, place, name)):
            there = self.machine(clock, place, name)
            if there is None:
                raise NotKnown(f"{name} is being made")
        return there

    def wait(self, clock, place, operation):
        """The operation's end: None, or the `No` that its errors make."""
        step = self.step_s
        try:
            while operation["status"] != "DONE":
                clock.sleep(step, f"Google's {operation['operationType']}")
                step = min(step * 1.5, 5)
                try:
                    operation = self.read(clock, f"zones/{place}/operations/{operation['name']}")
                except NotKnown:
                    continue        # asked again until the time is up
            return self.failure(operation)
        except (LookupError, TypeError, AttributeError):
            raise NotKnown("Google: an operation that can't be read") from None

    def failure(self, operation):
        errors = (operation.get("error") or {}).get("errors") or []
        status = int(operation.get("httpErrorStatusCode") or 0)
        if not errors and status < 400:
            return None
        codes = codes_of(errors)
        text = words(f"Google: {'; '.join(str(e.get('message') or e.get('code')) for e in errors) or status}", self._token)
        no = No(refusal(codes, text.partition(" ")[2]) or ("invalid" if status in (400, 403, 404, 409) else "unavailable"), text)
        no.codes = codes
        return no

    def seen(self, i):
        try:
            nets = [c for n in i.get("networkInterfaces") or [] for c in n.get("accessConfigs") or []]
            scheduling = i.get("scheduling") or {}
            return Seen(i["name"], last(i["zone"]), POWER[i["status"]], dict(i.get("labels") or {}), unix(i["creationTimestamp"]),
                        unix(i["lastStartTimestamp"]) if i.get("lastStartTimestamp") else None,
                        scheduling.get("provisioningModel") == "SPOT" or bool(scheduling.get("preemptible")), last(i["machineType"]),
                        next((c["natIP"] for c in nets if c.get("natIP")), None),
                        sum(int(d.get("diskSizeGb") or 0) for d in i.get("disks") or [] if d.get("type") != "SCRATCH") or None)
        except (LookupError, TypeError, ValueError, AttributeError) as e:
            raise NotKnown(f"Google: an instance that can't be read ({type(e).__name__})") from None

    # --- the contract

    def create(self, name, place, type, spot, disk_gb, image, labels, user_data, metadata):
        clock, outcome = Clock(self.call_s), None
        for word in (name, place, type):
            if not re.fullmatch(r"[a-z0-9-]+", word):
                raise No("invalid", f"{word!r} can't be the name of a machine, a zone or a type at Google")
        while True:
            inserts = [o for o in self.operations(clock, place, name) if last_word(o) == "insert"]
            if inserts and inserts[-1]["status"] != "DONE":
                outcome = self.wait(clock, place, inserts[-1]) or NotKnown(f"Google made {name}, and now it isn't there")
                inserts[-1] = dict(inserts[-1], status="DONE", error=isinstance(outcome, No))
            there = self.machine(clock, place, name)
            if there is not None:
                return self.made(there, labels, inserts)
            # A refusal counts only with this second look behind it: what is refused (for the quota, say) may be so because an earlier
            # request, whose answer was lost, has just begun to make the machine.
            if outcome is not None:
                raise outcome
            try:
                body = self.instance(self.type(clock, type, place), name, place, type, spot, disk_gb, image, labels, user_data, metadata)
            except No as e:
                outcome = e
                continue
            once = json.dumps([self.project, place, name, type, spot, disk_gb, image, inserts[-1]["id"] if inserts else None])
            status, answer = self.ask(clock, "POST", f"zones/{place}/instances", body, requestId=uuid.uuid5(uuid.NAMESPACE_URL, once))
            if status == 200:
                outcome = self.wait(clock, place, answer) or NotKnown(f"Google made {name}, and now it isn't there")
            else:
                outcome = self.error(status, answer)
                if status == 409 and "/disks/" in str(outcome):
                    outcome = No("invalid", str(outcome))       # a disk of that name, without its machine, will be there next time too
                elif status != 409 and isinstance(outcome, NotKnown):
                    raise outcome

    def made(self, instance, labels, inserts):
        """The machine there is. One whose insert has failed, or is not to be seen, can still be on its way out."""
        seen = self.seen(instance)
        if seen.labels.get("devcloud-change") != (labels or {}).get("devcloud-change"):
            raise No("invalid", f"{seen.name} is another change's machine")
        if seen.power == "starting" and not inserts or seen.power in ("starting", "stopping") and inserts and inserts[-1].get("error"):
            raise NotKnown(f"{seen.name} is there, but not whether it stays")
        return seen

    def instance(self, kind, name, place, type, spot, disk_gb, image, labels, user_data, metadata):
        """The body of an insert."""
        image = image or f"projects/ubuntu-os-cloud/global/images/family/{UBUNTU[kind['architecture']]}"
        if "projects/" in image:
            image = image[image.index("projects/"):]
        else:
            image = f"projects/{self.project}/global/images/{image}"
        disk = dict(sourceImage=image, diskType=f"zones/{place}/diskTypes/{kind['disk']}", labels=labels or {})
        if disk_gb:
            disk["diskSizeGb"] = str(disk_gb)
        net = dict(accessConfigs=[dict(name="External NAT", type="ONE_TO_ONE_NAT")])
        network, subnetwork = self.vars.get("network"), self.vars.get("subnetwork")
        if subnetwork:
            net["subnetwork"] = subnetwork if "/" in subnetwork else \
                f"projects/{self.project}/regions/{place.rpartition('-')[0]}/subnetworks/{subnetwork}"
        if network or not subnetwork:
            network = network or "default"
            net["network"] = network if "/" in network else f"projects/{self.project}/global/networks/{network}"
        items = {"block-project-ssh-keys": "TRUE", **({"user-data": user_data} if user_data else {}), **(metadata or {})}
        body = dict(name=name, machineType=f"zones/{place}/machineTypes/{type}", labels=labels or {},
                    disks=[dict(boot=True, autoDelete=True, initializeParams=disk)], networkInterfaces=[net],
                    metadata=dict(items=[dict(key=k, value=v) for k, v in items.items()]))
        if spot:
            body["scheduling"] = dict(provisioningModel="SPOT", instanceTerminationAction="STOP", onHostMaintenance="TERMINATE",
                                      automaticRestart=False)
        elif kind["cards"] or "-metal" in type or family(type) in ("h3", "h4d"):
            body["scheduling"] = dict(onHostMaintenance="TERMINATE", automaticRestart=True)
        tags = self.vars.get("tags") or []
        if tags:
            body["tags"] = dict(items=tags.replace(",", " ").split() if isinstance(tags, str) else list(tags))
        return body

    def get(self, name, place):
        there = self.look(Clock(self.call_s), place, name)
        return None if there is None else self.seen(there)

    def list(self, label, value):
        found, clock = [], Clock(self.call_s)
        for page in self.pages(clock, "aggregated/instances", filter=f'labels.{label}="{value}"'):
            zones = page.get("items", {})
            if page.get("kind") != "compute#instanceAggregatedList" or not isinstance(zones, dict):
                raise NotKnown("Google: a list that can't be read")
            for zone in zones.values():
                self.whole(zone)
                found += map(self.seen, zone.get("instances") or [])
        return [seen for seen in found if seen.labels.get(label) == value]

    def start(self, name, place, metadata=None):
        clock = Clock(self.call_s)
        failed = None
        while True:
            there = self.look(clock, place, name)
            if there is None:
                raise No("invalid", f"there is no {name} to start")
            power = self.seen(there).power
            if power == "on":
                return self.set_metadata(clock, there, place, name, metadata or {})
            going = [o for o in self.operations(clock, place, name) if o["status"] != "DONE" and last_word(o) in ("start", "resume", "insert")]
            if going:
                failed = self.wait(clock, place, going[-1])
                if failed is None:
                    return
                continue
            if power == "starting":
                if failed:
                    raise NotKnown(f"{name} is starting, though: {failed}")
                return
            if failed:
                raise failed
            if power == "stopping":
                clock.sleep(self.step_s * 3, f"{name}'s stop")
                continue
            self.set_metadata(clock, there, place, name, metadata or {})
            status, answer = self.ask(clock, "POST", f"zones/{place}/instances/{name}/{'resume' if there['status'] == 'SUSPENDED' else 'start'}")
            if status == 200:
                failed = self.wait(clock, place, answer)
                if failed is None:
                    return
            else:
                failed = self.error(status, answer)
                if isinstance(failed, NotKnown):
                    raise failed

    def set_metadata(self, clock, there, place, name, pairs):
        """The pairs, beside those the instance has. Someone else's change in between is a conflict, and it is read again."""
        while True:
            now = there.get("metadata") or {}
            try:
                items = {i["key"]: i.get("value", "") for i in now.get("items") or []}
            except (LookupError, TypeError):
                raise NotKnown("Google: an instance's metadata that can't be read") from None
            if pairs.items() <= items.items():
                return
            body = dict(fingerprint=now.get("fingerprint"), items=[dict(key=k, value=v) for k, v in {**items, **pairs}.items()])
            status, answer = self.ask(clock, "POST", f"zones/{place}/instances/{name}/setMetadata", body)
            if status == 200:
                failed = self.wait(clock, place, answer)
                if failed is None:
                    return
                if "CONDITION_NOT_MET" not in failed.codes:
                    raise failed
            elif status != 412:
                raise self.error(status, answer)
            clock.sleep(self.step_s, "a change of the metadata by someone else")
            there = self.machine(clock, place, name)
            if there is None:
                raise No("invalid", f"there is no {name} to start")

    def stop(self, name, place):
        clock = Clock(self.call_s)
        there = self.look(clock, place, name)
        if there is None or self.seen(there).power in ("off", "stopping"):
            return
        scratch = any(d.get("type") == "SCRATCH" for d in there.get("disks") or [])
        self.begin(clock, "POST", f"zones/{place}/instances/{name}/stop", **(dict(discardLocalSsd="true") if scratch else {}))

    def delete(self, name, place):
        clock = Clock(self.call_s)
        if self.look(clock, place, name) is not None:
            self.begin(clock, "DELETE", f"zones/{place}/instances/{name}")

    def begin(self, clock, method, url, **query):
        """Begins a stop or a delete. Its end is not waited for: `get` tells."""
        status, answer = self.ask(clock, method, url, **query)
        if status == 404:
            return
        if status != 200:
            raise self.error(status, answer)
        if answer.get("status") == "DONE" and (failed := self.failure(answer)):
            raise failed

    # --- types and prices

    def type(self, clock, name, place):
        """What an insert and a price need to know of a machine type."""
        if (name, place) not in self.types:
            status, answer = self.ask(clock, "GET", f"zones/{place}/machineTypes/{name}")
            if status == 404 and "/machineTypes/" in str(answer.get("error")):
                raise No("unavailable", f"Google has no {name} in {place}")
            if status != 200:
                raise NotKnown(str(self.error(status, answer)))
            series = family(name)
            generation = re.match(r"[a-z]+(\d+)", series)
            try:
                self.types[name, place] = dict(
                    cores=answer["guestCpus"], gb=answer["memoryMb"] / 1024,
                    cards=[(last(a["guestAcceleratorType"]), a["guestAcceleratorCount"]) for a in answer.get("accelerators") or []],
                    ssds=int((answer.get("bundledLocalSsds") or {}).get("partitionCount") or 0),
                    architecture=answer["architecture"] if answer.get("architecture") in UBUNTU else "ARM64" if series in ARM else "X86_64",
                    # From the fourth generation on, and for A3 Ultra, there is no Persistent Disk.
                    disk="hyperdisk-balanced" if generation and int(generation[1]) >= 4 or name.startswith("a3-ultra") else "pd-balanced")
            except (LookupError, TypeError, ValueError):
                raise NotKnown("Google: a machine type that can't be read") from None
        return self.types[name, place]

    def price(self, type, place, spot, disk_gb):
        clock = Clock(self.call_s)
        try:
            rates, kind = self.prices.get(clock), self.type(clock, type, place)
            region = place.rpartition("-")[0]
            on, off = priced(rates, region, type, kind, spot, disk_gb)
            return dict(on=round(on, 6), off=round(off, 6), currency="USD")
        except Exception:       # a type without a rate, an API that isn't enabled: the price can't be known
            return None

    def read_prices(self, clock):
        rates, token = {}, ""
        while token is not None:
            answer = self.read(clock, f"{self.BILLING}/{COMPUTE}/skus", currencyCode="USD", pageSize=5000, **(dict(pageToken=token) if token else {}))
            for sku in answer["skus"]:
                add_rate(rates, sku)
            token = answer.get("nextPageToken") or None
        if not rates:
            raise NotKnown("Google: a price list without prices")
        return rates


def last_word(operation):
    """`insert`, or `compute.instances.insert`."""
    return str(operation.get("operationType")).rpartition(".")[2]


# --- the billing catalog. It names things only in sentences, such as "Spot Preemptible C4D Instance Core running in Iowa",
# "Nvidia L4 GPU attached to Spot Preemptible VMs running in Iowa", "Balanced PD Capacity in Iowa".

_MACHINE = re.compile(r"(?:(?P<series>[A-Z][A-Za-z0-9]*?)(?: AMD| Arm| Intel)?(?: Predefined)?|(?P<named>Compute optimized|(?:M3 )?Memory-optimized))??"
                      r"(?P<custom> ?Custom)?(?: Instance)? (?P<what>Core|Ram|RAM|Local SSD)")
_NAMED = {"Compute optimized": "c2", "Memory-optimized": "m1", "M3 Memory-optimized": "m3", None: "n1"}
_FLAT = {"Balanced PD Capacity": "pd-balanced", "Hyperdisk Balanced Capacity": "hyperdisk-balanced", "Hyperdisk Balanced IOPS": "iops",
         "Hyperdisk Balanced Throughput": "throughput", "SSD backed Local Storage": "local ssd"}


def add_rate(rates, sku):
    """Puts one line of the catalog under "on/…" or "spot/…", by region, per hour."""
    text, usage = sku.get("description", ""), (sku.get("category") or {}).get("usageType")
    if usage not in ("OnDemand", "Preemptible"):
        return
    # Some Spot lines have the usage type OnDemand.
    model = "spot" if usage == "Preemptible" or "Spot Preemptible" in text else "on"
    what = re.split(r" running in | in ", text)[0].replace("Spot Preemptible ", "", 1).replace(" attached to VMs", "")
    if text.startswith("External IP Charge on a "):
        key = "address"
    elif what in _FLAT:
        key = _FLAT[what]
    elif machine := _MACHINE.fullmatch(what):
        series = machine["series"].lower() if machine["series"] else _NAMED[machine["named"]]
        key = f"{series}{'-custom' if machine['custom'] else ''} {machine['what'].lower()}"
    elif card := next((c for names in CARDS.values() for c in names
                       if what in (f"Nvidia {c} GPU", f"Nvidia Tesla {c} GPU", f"{c} GPU", c, f"A4 Nvidia {c} (1 gpu slice)")), None):
        key = f"card {card}"
    else:
        return
    try:
        expression = sku["pricingInfo"][0]["pricingExpression"]
        # The last tier: an earlier one is what Google gives an account free each month.
        unit = expression["tieredRates"][-1]["unitPrice"]
        rate = int(unit.get("units") or 0) + (unit.get("nanos") or 0) / 1e9
        per = expression["usageUnit"].rpartition(".")[2]
        rate = rate if per == "h" else rate / MONTH_H if per == "mo" else None
    except (LookupError, TypeError, ValueError, AttributeError):
        return
    if rate is not None:
        for region in sku.get("serviceRegions") or []:
            rates.setdefault(f"{model}/{key}", {}).setdefault(region, rate)


def priced(rates, region, type, kind, spot, disk_gb):
    """(on, off) per hour. A KeyError or a TypeError is a rate that the catalog doesn't have."""
    def rate(key, model="spot" if spot else "on"):
        return rates[f"{model}/{key}"][region]

    disk_gb = disk_gb or 10
    disk = disk_gb * rate(kind["disk"], "on")
    if kind["disk"] == "hyperdisk-balanced" and disk_gb > 6:
        # What Google gives a disk that asks for no figures, beyond the 3,000 IOPS and 140 MiB/s that cost nothing.
        disk += (min(160_000, 6 * disk_gb + 3000) - 3000) * rate("iops", "on")
        disk += (min(2400, 1.5 * disk_gb + 140) - 140) * rate("throughput", "on")

    series, cores = family(type), SHARED.get(type, kind["cores"])
    if type.endswith("-ext") or series in ("f1", "g1") or kind["ssds"] and series.startswith("z"):
        raise KeyError(type)        # memory billed apart, whole-machine prices, SSDs of another size
    on = disk
    if series != "a4":              # the price of an A4's cards is the whole machine's
        if "custom" in type:
            series += "-custom"
        elif type.startswith("a3-ultra"):
            series = "a3ultra"
        on += cores * rate(f"{series} core") + kind["gb"] * rate(f"{series} ram")
    for card, count in kind["cards"]:
        on += count * next(rate(f"card {name}") for name in CARDS[card.removesuffix("-vws")] if f"{'spot' if spot else 'on'}/card {name}" in rates)
    if kind["ssds"]:
        own = f"{'spot' if spot else 'on'}/{series} local ssd"
        on += 375 * kind["ssds"] * rate(f"{series} local ssd" if own in rates else "local ssd")
    # The address's line has no region of its own, and Google's list price for it is a fixed one.
    address = rates.get(f"{'spot' if spot else 'on'}/address") or {}
    return on + address.get(region, address.get("global", 0.0025 if spot else 0.005)), disk
