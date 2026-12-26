"""Hetzner Cloud. The secret is a project's API token; `vars` may name an `ssh_key` of the project (its name or id), without which
Hetzner mails the account's owner a root password for every server.

A server's name is unique in its project, whatever the location, and that is what keeps a repeated create from making a second
one. So the name alone finds a server here: `place` is only where `create` makes it, and `Seen.place` says where it is.
There is no Spot, no metadata beside `user_data`, and a server that is off costs what it costs running."""

import json
import urllib.parse

from . import CALL_S, Clock, No, NotKnown, PriceList, Seen, request, unix, words

UBUNTU = "ubuntu-24.04"
POWER = dict(running="on", initializing="starting", starting="starting", migrating="starting", rebuilding="starting",
             stopping="stopping", deleting="stopping", off="off")
# Codes that refuse nothing for good, whatever their status: `service_error` is a fault inside Hetzner under a 422.
UNCLEAR = ("unauthorized", "conflict", "locked", "rate_limit_exceeded", "service_error", "server_error", "timeout", "unavailable",
           "bad_gateway")
UNAVAILABLE = ("resource_unavailable", "placement_error", "maintenance", "server_type_unavailable", "location_unavailable",
               "unsupported_location_for_server_type")


class Hetzner:
    API = "https://api.hetzner.cloud/v1"
    STOPS = False
    BILLED_HOURLY = True
    METADATA = False
    call_s, step_s = CALL_S, 2

    def __init__(self, secret, vars, state_dir):
        self._token = secret.strip()
        self.ssh_key = vars.get("ssh_key")
        self.types = {}
        self.prices = PriceList(state_dir, "prices-hetzner.json", self.read_prices)

    # --- asking

    def ask(self, clock, method, path, body=None, **query):
        url = f"{self.API}{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        return request(clock, method, url, headers, json.dumps(body).encode() if body is not None else None)

    def error(self, status, answer):
        """What an answer that is no success says: `No` if it is a refusal, else `NotKnown`."""
        error = answer.get("error")
        error = error if isinstance(error, dict) else {}
        code, message = str(error.get("code") or ""), str(error.get("message") or "")
        text = words(f"Hetzner: {message or 'no reason given'} ({code or status})", self._token)
        if not code or status in (401, 408, 409, 429) or status >= 500 or code in UNCLEAR:
            return NotKnown(text)
        if code == "resource_limit_exceeded":
            return No("limit", text)
        if code in UNAVAILABLE or "unsupported location" in message.lower():
            return No("unavailable", text)
        return No("invalid", text)

    def read(self, clock, path, key, **query):
        """What a GET holds under `key`. Nothing about a machine follows from a refusal to read."""
        status, answer = self.ask(clock, "GET", path, **query)
        if status != 200:
            raise NotKnown(str(self.error(status, answer)))
        if key not in answer:
            raise NotKnown(f"Hetzner: an answer without {key!r}")
        return answer[key]

    def pages(self, clock, path, key, **query):
        """Every page's items, or an exception."""
        items, page, total = {}, 1, None
        while page:
            status, answer = self.ask(clock, "GET", path, **query, sort="id:asc", per_page=50, page=page)
            if status != 200:
                raise NotKnown(str(self.error(status, answer)))
            try:
                more = answer["meta"]["pagination"]
                items.update((item["id"], item) for item in answer[key])
                # A deletion between two pages moves an item from the next page to one already read.
                if page > 1 and more["total_entries"] != total:
                    raise NotKnown("Hetzner: the list changed while it was read")
                total, after = more["total_entries"], more["next_page"]
            except (LookupError, TypeError):
                raise NotKnown("Hetzner: a page of a list that can't be read") from None
            if after is not None and after <= page:
                raise NotKnown("Hetzner: a list that leads back to itself")
            page = after
        if total is not None and total != len(items):
            raise NotKnown("Hetzner: a list cut short")
        return list(items.values())

    def find(self, clock, name):
        """The server as Hetzner describes it, or None on its word."""
        found = self.read(clock, "/servers", "servers", name=name)
        if found == []:
            return None
        try:
            return next(server for server in found if server["name"] == name)
        except (StopIteration, LookupError, TypeError):
            raise NotKnown("Hetzner: an answer about other servers than the one asked for") from None

    def seen(self, server):
        try:
            address = (server["public_net"].get("ipv4") or {}).get("ip")
            return Seen(server["name"], server["location"]["name"], POWER[server["status"]], dict(server["labels"]),
                        unix(server["created"]), None, False, server["server_type"]["name"], address or None)
        except (LookupError, TypeError, ValueError, AttributeError) as e:
            raise NotKnown(f"Hetzner: a server that can't be read ({type(e).__name__})") from None

    def wait(self, clock, action):
        """The action's end: None, or its error as Hetzner puts it."""
        try:
            while action["status"] == "running":
                clock.sleep(self.step_s, f"Hetzner's {action['command']}")
                try:
                    action = self.read(clock, f"/actions/{action['id']}", "action")
                except NotKnown:
                    continue        # asked again until the time is up
            if action["status"] == "success":
                return None
            error = action["error"]
            return words(f"Hetzner: {error['message']} ({error['code']})", self._token)
        except (LookupError, TypeError):
            raise NotKnown("Hetzner: an action that can't be read") from None

    # --- the contract

    def create(self, name, place, type, spot, disk_gb, image, labels, user_data, metadata):
        if spot:
            raise No("unavailable", "Hetzner has no Spot servers")
        if metadata:
            raise No("invalid", "a Hetzner server has no metadata beside its user_data")
        clock, outcome = Clock(self.call_s), None
        while True:
            there = self.find(clock, name)
            if there is not None:
                return self.made(clock, there, labels)
            # A refusal counts only with this second look behind it: what is refused may be so because an earlier request, whose
            # answer was lost, has just made the server.
            if outcome is not None:
                raise outcome
            try:
                kind = self.type(clock, type)
                if disk_gb and disk_gb > kind["disk"]:
                    raise No("invalid", f"a {type} has a disk of {kind['disk']} GB and can't have one of {disk_gb}")
                body = dict(name=name, location=place, server_type=type, image=self.image(clock, image, kind["architecture"]),
                            labels=labels or {}, user_data=user_data or "", start_after_create=True)
            except No as e:
                outcome = e
                continue
            if self.ssh_key:
                body["ssh_keys"] = [str(self.ssh_key)]
            status, answer = self.ask(clock, "POST", "/servers", body)
            if status == 201 and "action" in answer:
                failed = self.wait(clock, answer["action"])
                outcome = No("unavailable", failed) if failed else NotKnown(f"Hetzner made {name}, and now it isn't there")
            elif status < 300:
                raise NotKnown(f"Hetzner: an answer to a create that can't be read (status {status})")
            else:
                outcome = self.error(status, answer)
                if status != 409 and isinstance(outcome, NotKnown):
                    raise outcome

    def made(self, clock, server, labels):
        """The server there is, once its creation has ended."""
        seen = self.seen(server)
        change = (labels or {}).get("devcloud-change")
        if seen.labels.get("devcloud-change") != change:
            raise No("invalid", f"{seen.name} is another change's machine")
        if server["status"] == "initializing":
            creations = [a for a in self.read(clock, f"/servers/{server['id']}/actions", "actions", per_page=50)
                         if a.get("command") == "create_server"]
            for action in creations:
                if failed := self.wait(clock, action):
                    raise NotKnown(f"{seen.name} is there though its creation failed: {failed}")
            return self.seen(self.find(clock, seen.name) or server)
        return seen

    def get(self, name, place):
        there = self.find(Clock(self.call_s), name)
        return None if there is None else self.seen(there)

    def list(self, label, value):
        found = self.pages(Clock(self.call_s), "/servers", "servers", label_selector=f"{label}=={value}")
        return [seen for seen in map(self.seen, found) if seen.labels.get(label) == value]

    def start(self, name, place, metadata=None):
        if metadata:
            raise No("invalid", "a Hetzner server's metadata can't be set")
        clock = Clock(self.call_s)
        there = self.find(clock, name)
        if there is None:
            raise No("invalid", f"there is no {name} to start")
        if self.seen(there).power in ("on", "starting"):
            return
        failed = self.act(clock, there, "poweron")
        if failed:
            raise No("unavailable", failed)

    def stop(self, name, place):
        """Asks the system to shut down; cuts the power if it hasn't by the end of the call's time."""
        clock = Clock(self.call_s)
        there = self.find(clock, name)
        if there is None or self.seen(there).power == "off":
            return
        self.act(clock, there, "shutdown")
        while clock.left() > self.call_s / 3:
            there = self.find(clock, name)
            if there is None or self.seen(there).power == "off":
                return
            clock.sleep(self.step_s, "a shutdown")
        if failed := self.act(clock, there, "poweroff"):
            raise NotKnown(failed)

    def act(self, clock, server, what):
        status, answer = self.ask(clock, "POST", f"/servers/{server['id']}/actions/{what}")
        if status != 201 or "action" not in answer:
            raise self.error(status, answer)
        return self.wait(clock, answer["action"])

    def delete(self, name, place):
        clock = Clock(self.call_s)
        there = self.find(clock, name)
        if there is None or there.get("status") == "deleting":
            return
        status, answer = self.ask(clock, "DELETE", f"/servers/{there['id']}")
        if status >= 300 and (answer.get("error") or {}).get("code") != "not_found":
            raise self.error(status, answer)

    def price(self, type, place, spot, disk_gb):
        """Net, with the disk, which is the type's own, and the IPv4 address."""
        prices = None if spot else self.prices.get(Clock(self.call_s))
        try:
            hour = round(prices["types"][type][place] + prices["ipv4"][place], 6)
        except (LookupError, TypeError):
            return None
        return dict(on=hour, off=hour, currency=prices["currency"])

    # --- what they need

    def type(self, clock, name):
        if name not in self.types:
            found = self.read(clock, "/server_types", "server_types", name=name)
            if not found:
                raise No("invalid", f"Hetzner has no server type {name!r}")
            try:
                self.types[name] = dict(disk=found[0]["disk"], architecture=found[0]["architecture"])
            except (LookupError, TypeError):
                raise NotKnown("Hetzner: a server type that can't be read") from None
        return self.types[name]

    def image(self, clock, wanted, architecture):
        """An image's id. `wanted` is a system image's name, a snapshot's description, or an id; an x86 and an Arm image share a name."""
        wanted = str(wanted or UBUNTU)
        if wanted.isdigit():
            return wanted
        named = self.read(clock, "/images", "images", name=wanted, architecture=architecture)
        if not named:
            named = [i for i in self.pages(clock, "/images", "images", type="snapshot", status="available", architecture=architecture)
                     if i.get("description") == wanted]
        if not named:
            raise No("invalid", f"Hetzner has no {architecture} image or snapshot {wanted!r}")
        return str(max(named, key=lambda i: i["id"])["id"])

    def read_prices(self, clock):
        pricing = self.read(clock, "/pricing", "pricing")

        def hourly(prices):
            return {p["location"]: float(p["price_hourly"]["net"]) for p in prices}
        return dict(currency=pricing["currency"], types={t["name"]: hourly(t["prices"]) for t in pricing["server_types"]},
                    ipv4={ip["type"]: hourly(ip["prices"]) for ip in pricing["primary_ips"]}["ipv4"])
