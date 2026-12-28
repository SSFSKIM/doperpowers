"""The pool's Google provider against a stand-in for its APIs: operations that end badly, or in another call, or after the coordinator has
been started anew; lists cut short; prices out of the catalog's sentences."""

import base64
import itertools
import json
import pathlib
import re
import subprocess
import time
import traceback
import unittest

from pool_cloud_standin import LOST, NO_ANSWER, Cloud, CloudCase
from pool.coord.cloud import No, NotKnown, open_account
from pool.coord.cloud.gce import add_rate

KEY = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"], capture_output=True, text=True, check=True).stdout
LABELS = {"devcloud-pool": "p", "devcloud-role": "worker", "devcloud-kind": "big", "devcloud-change": "7"}
ZONE = "z-east1-b"
STOCKOUT = ("ZONE_RESOURCE_POOL_EXHAUSTED_WITH_DETAILS", "A c4d-standard-8 VM instance is currently unavailable in the z-east1-b zone.")
QUOTA = ("QUOTA_EXCEEDED", "Quota 'CPUS' exceeded.  Limit: 24.0 in region z-east1.")
RATE_LIMIT = "Quota exceeded for quota metric 'Queries' and limit 'Queries per minute' of service 'compute.googleapis.com' for consumer 'project_number:1'."


def error(status, reason, message="no", **more):
    return status, dict(error=dict(code=status, message=message, errors=[dict(reason=reason, message=message, domain="global")], **more))


class Gce(Cloud):
    TYPES = {"c4d-standard-8": dict(guestCpus=8, memoryMb=31744, architecture="X86_64"),
             "c4a-standard-8": dict(guestCpus=8, memoryMb=32768, architecture="ARM64"),
             "n2-custom-4-8192": dict(guestCpus=4, memoryMb=8192),
             "g2-standard-4": dict(guestCpus=4, memoryMb=16384, accelerators=[dict(guestAcceleratorType="nvidia-l4", guestAcceleratorCount=1)]),
             "c3-standard-8-lssd": dict(guestCpus=8, memoryMb=32768, bundledLocalSsds=dict(partitionCount=2)),
             "e2-small": dict(guestCpus=2, memoryMb=2048, isSharedCpu=True)}

    def __init__(self):
        super().__init__()
        self.instances, self.ops, self.ids, self.tokens = {}, [], itertools.count(1000), []
        self.looks_left = 0             # how often an operation is still running when it is looked at
        self.fails = {}                 # operation type: (code, message)
        self.per_page = 500
        self.skus = []
        self.conflicts = 0

    # The real one names it with www.googleapis.com, whatever host was asked.
    def link(self, zone, name):
        return f"https://www.googleapis.com/compute/v1/projects/proj/zones/{zone}/instances/{name}"

    def op(self, kind, zone, name, then=lambda: None, undo=lambda: None, request=None, **more):
        n = next(self.ids)
        o = dict(id=str(n), name=f"operation-{n}", kind="compute#operation", operationType=kind, targetLink=self.link(zone, name), zone=zone,
                 status="RUNNING", insertTime=f"2026-12-27T01:{n % 3600 // 60:02d}:{n % 60:02d}.123-08:00", _left=self.looks_left, _then=then, _undo=undo,
                 _request=request, **more)
        self.ops.append(o)
        return self.show(o)

    def end(self, o):
        o["status"] = "DONE"
        kind = o["operationType"]
        if kind in self.fails:
            code, message = self.fails[kind]
            o["error"] = dict(errors=[dict(code=code, message=message)])
            o["httpErrorStatusCode"] = 503
            o["_undo"]()
        else:
            o["_then"]()

    def show(self, o):
        if o["status"] != "DONE":
            if o["_left"] <= 0:
                self.end(o)
            o["_left"] -= 1
        return {k: v for k, v in o.items() if not k.startswith("_")}

    def instance(self, name, zone=ZONE, **more):
        i = dict(kind="compute#instance", id="1", name=name, zone=f"https://x/zones/{zone}", status="RUNNING", labels={},
                 machineType=f"https://x/zones/{zone}/machineTypes/c4d-standard-8", creationTimestamp="2026-12-26T17:02:03.456-08:00",
                 lastStartTimestamp="2026-12-26T17:02:13.4-08:00", scheduling=dict(provisioningModel="STANDARD", preemptible=False),
                 networkInterfaces=[dict(accessConfigs=[dict(natIP="192.0.2.9")])], metadata=dict(fingerprint="f0", items=[]), disks=[])
        i.update(more)
        self.instances[zone, name] = i
        return i

    def answer(self, method, path, query, body, headers):
        if path == "/token":
            head, claims, signature = body["assertion"].split(".")
            self.tokens.append((f"{head}.{claims}".encode(), base64.urlsafe_b64decode(signature + "=="), json.loads(base64.urlsafe_b64decode(claims + "=="))))
            return 200, dict(access_token=f"access-{len(self.tokens)}", expires_in=3599, token_type="Bearer")
        if headers["Authorization"] != f"Bearer access-{len(self.tokens)}":
            return error(401, "authError", "Invalid Credentials")
        if path.endswith("/skus"):
            at = int(query.get("pageToken") or 0)
            return 200, dict(skus=self.skus[at:at + 3], nextPageToken=str(at + 3) if at + 3 < len(self.skus) else "")
        path = path.removeprefix("/projects/proj/")
        at = int(query.get("pageToken") or 0)
        if path == "aggregated/instances":
            key, value = re.fullmatch(r'labels\.(\S+)="(.*)"', query["filter"]).groups()
            found = [i for i in self.instances.values() if i["labels"].get(key) == value]
            zones = {f"zones/{z}": dict(warning=dict(code="NO_RESULTS_ON_PAGE")) for z in (ZONE, "z-east1-c", "z-west1-a")}
            for i in found[at:at + self.per_page]:
                zone = zones[f"zones/{i['zone'].rpartition('/')[2]}"]
                zone.pop("warning", None)
                zone.setdefault("instances", []).append(i)
            return 200, dict(kind="compute#instanceAggregatedList", items=zones,
                             **(dict(nextPageToken=str(at + self.per_page)) if at + self.per_page < len(found) else {}))
        _, zone, what, *rest = path.split("/")
        if what == "machineTypes":
            if rest[0] not in self.TYPES:
                return error(404, "notFound", f"The resource 'projects/proj/zones/{zone}/machineTypes/{rest[0]}' was not found")
            return 200, dict(name=rest[0], **self.TYPES[rest[0]])
        if what == "operations":
            if rest:
                return 200, self.show(next(o for o in self.ops if o["name"] == rest[0]))
            wanted = re.fullmatch(r'targetLink eq "(.*)"', query["filter"])[1]
            found = [o for o in self.ops if re.fullmatch(wanted, o["targetLink"])]
            return 200, dict(kind="compute#operationList", items=[self.show(o) for o in reversed(found[at:at + self.per_page])],
                             **(dict(nextPageToken=str(at + self.per_page)) if at + self.per_page < len(found) else {}))
        if method == "POST" and not rest:
            return self.insert(zone, body, query.get("requestId"))
        name, i = rest[0], self.instances.get((zone, rest[0]))
        if i is None:
            return error(404, "notFound", f"The resource 'projects/proj/zones/{zone}/instances/{name}' was not found")
        if method == "GET":
            return 200, i
        if method == "DELETE":
            i["status"] = "STOPPING"
            return 200, self.op("delete", zone, name, lambda: self.instances.pop((zone, name)))
        verb = rest[1]
        if verb == "setMetadata":
            if self.conflicts:
                self.conflicts -= 1
                i["metadata"]["fingerprint"] += "x"
                i["metadata"]["items"].append(dict(key=f"other{self.conflicts}", value="1"))
            if body["fingerprint"] != i["metadata"]["fingerprint"]:
                return error(412, "conditionNotMet", "Supplied fingerprint does not match current metadata fingerprint.")
            return 200, self.op("setMetadata", zone, name, lambda: i.update(metadata=dict(fingerprint=body["fingerprint"] + "1", items=body["items"])))
        if verb == "stop":
            i["status"] = "STOPPING"
            return 200, self.op("stop", zone, name, lambda: i.update(status="TERMINATED"))
        if verb in ("start", "resume"):
            if i["status"] == "STOPPING":
                return error(400, "resourceNotReady", "The resource is not ready")
            i["status"] = "PROVISIONING"
            return 200, self.op(verb, zone, name, lambda: i.update(status="RUNNING"), lambda: i.update(status="TERMINATED"))
        raise AssertionError(path)

    def insert(self, zone, body, request):
        name = body["name"]
        known = next((o for o in self.ops if o["_request"] == request), None)
        if known:
            return 200, self.show(known)
        if (zone, name) in self.instances:
            return error(409, "alreadyExists", f"The resource 'projects/proj/zones/{zone}/instances/{name}' already exists")
        i = self.instance(name, zone, status="PROVISIONING", labels=body["labels"], scheduling=body.get("scheduling") or {},
                          metadata=dict(fingerprint="f0", items=body["metadata"]["items"]))
        return 200, self.op("insert", zone, name, lambda: i.update(status="RUNNING"), lambda: self.instances.pop((zone, name), None), request)


class GceCase(CloudCase):
    Standin = Gce

    def setUp(self):
        super().setUp()
        self.account = self.open()

    def secret(self):
        return json.dumps(dict(type="service_account", project_id="own", private_key=KEY, client_email="pool@proj.example", token_uri=f"{self.cloud.url}/token"))

    def open(self, **vars):
        account = open_account("gce", self.secret(), dict(project="proj", **vars), self.state)
        account.API = account.BILLING = self.cloud.url
        account.step_s, account.call_s = 0.01, 3
        return account

    def create(self, name="dcp-big-7", place=ZONE, account=None, **more):
        asked = dict(type="c4d-standard-8", spot=True, disk_gb=300, image=None, labels=LABELS, user_data="#!/bin/sh\n", metadata={"devcloud-join": "k1"})
        return (account or self.account).create(name, place, **{**asked, **more})

    def inserts(self):
        return self.cloud.asked("POST", "/instances$")


class Create(GceCase):
    def test_a_spot_machine(self):
        self.cloud.looks_left = 3
        seen = self.create()
        self.assertEqual((seen.name, seen.place, seen.power, seen.labels, seen.type, seen.spot, seen.address, seen.made, seen.started),
                         ("dcp-big-7", ZONE, "on", LABELS, "c4d-standard-8", True, "192.0.2.9", 1798333323, 1798333333))
        [(_, _, _, body)] = self.inserts()
        self.assertEqual(body["scheduling"], dict(provisioningModel="SPOT", instanceTerminationAction="STOP", onHostMaintenance="TERMINATE", automaticRestart=False))
        [disk] = body["disks"]
        self.assertEqual((disk["autoDelete"], disk["boot"]), (True, True))
        self.assertEqual(disk["initializeParams"], dict(sourceImage="projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64", diskSizeGb="300",
                                                        diskType=f"zones/{ZONE}/diskTypes/hyperdisk-balanced", labels=LABELS))
        self.assertEqual({i["key"]: i["value"] for i in body["metadata"]["items"]},
                         {"block-project-ssh-keys": "TRUE", "user-data": "#!/bin/sh\n", "devcloud-join": "k1"})
        self.assertNotIn("serviceAccounts", body)
        self.assertEqual(body["networkInterfaces"], [dict(network="projects/proj/global/networks/default", accessConfigs=[dict(name="External NAT", type="ONE_TO_ONE_NAT")])])

    def test_the_other_ways_to_ask(self):
        account = self.open(subnetwork="sub", tags="a, b")
        for n, (more, find) in enumerate([
                (dict(type="g2-standard-4", image="mine"), lambda b: (b["scheduling"]["onHostMaintenance"], b["disks"][0]["initializeParams"]["sourceImage"])),
                (dict(type="c4a-standard-8"), lambda b: (b.get("scheduling"), b["disks"][0]["initializeParams"]["sourceImage"])),
                (dict(image="family/f"), lambda b: (b["networkInterfaces"][0]["subnetwork"], b["disks"][0]["initializeParams"]["sourceImage"])),
                (dict(image="https://www.googleapis.com/compute/v1/projects/o/global/images/i"), lambda b: (b["tags"], b["disks"][0]["initializeParams"]["sourceImage"]))]):
            self.create(f"m{n}", spot=False, account=account, **more)
            self.assertEqual(find(self.inserts()[-1][3]), [
                ("TERMINATE", "projects/proj/global/images/mine"), (None, "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-arm64"),
                ("projects/proj/regions/z-east1/subnetworks/sub", "projects/proj/global/images/family/f"), (dict(items=["a", "b"]), "projects/o/global/images/i")][n])

    def test_again_is_the_same_machine(self):
        self.assertEqual(self.create(), self.create())
        self.assertEqual(len(self.inserts()), 1)

    def test_an_answer_that_never_came(self):
        for n, how in enumerate(LOST):
            with self.subTest(how):
                self.cloud.trouble("POST", "/instances$", how)
                self.unclear(self.create, f"dcp-big-{n}")
                self.assertEqual(self.create(f"dcp-big-{n}").power, "on")
        self.assertEqual(len([o for o in self.cloud.ops if o["operationType"] == "insert"]), len(LOST))

    def test_no_answer_is_no_refusal(self):
        for status, body in [*NO_ANSWER, error(409, "conflict"), error(403, "rateLimitExceeded", "Rate Limit Exceeded"), error(400, "resourceNotReady"),
                             error(403, "quotaExceeded", RATE_LIMIT), error(503, "backendError"), (403, b"<html>"), (404, dict(message="no route"))]:
            for method, path in (("POST", "/instances$"), ("GET", "/instances/"), ("GET", "/operations$"), ("GET", "/machineTypes/"), ("POST", "/token")):
                with self.subTest(status=status, body=body, path=path):
                    self.account = self.open()
                    self.cloud.trouble(method, path, "answer", status=status, body=body)
                    self.unclear(self.create)
                    self.cloud.troubles.clear()
        self.assertEqual(self.cloud.instances, {})

    def test_refusals_in_the_answer(self):
        for (status, body), kind in [(error(403, "quotaExceeded", QUOTA[1]), "quota"), (error(429, "QUOTA_EXCEEDED", QUOTA[1]), "quota"),
                                     (error(503, *STOCKOUT), "unavailable"), (error(403, "limitExceeded"), "limit"),
                                     (error(403, "forbidden", "This API method requires billing to be enabled. Please enable billing on project #1"), "unpaid"),
                                     (error(400, "invalid", "Invalid value for field 'resource.machineType': ''."), "unavailable"),
                                     (error(400, "invalid", "Invalid value for field 'resource.name': 'X'."), "invalid"),
                                     (error(412, "conditionNotMet", "Constraint constraints/compute.vmExternalIpAccess violated"), "invalid"),
                                     (error(404, "notFound", "The resource 'projects/proj/global/networks/default' was not found"), "invalid"),
                                     (error(409, "alreadyExists", f"The resource 'projects/proj/zones/{ZONE}/disks/dcp-big-7' already exists"), "invalid")]:
            with self.subTest(body):
                self.cloud.trouble("POST", "/instances$", "answer", status=status, body=body)
                self.refuses(kind, self.create)
        self.refuses("unavailable", self.create, type="none-1")
        self.refuses("invalid", self.create, type="../x")

    def test_a_stockout_is_the_operations_end(self):
        for (code, message), kind in [(STOCKOUT, "unavailable"), (QUOTA, "quota"), (("INTERNAL_ERROR", "Internal error."), "unavailable")]:
            self.cloud.fails, self.cloud.looks_left = dict(insert=(code, message)), 3
            self.assertIn(message.split()[0], self.refuses(kind, self.create))
        self.assertEqual(len(self.inserts()), 3)        # repeated on purpose, it is tried again
        self.cloud.fails = {}
        self.assertEqual(self.create(spot=False).power, "on")

    def test_an_operation_that_outlasts_the_call(self):
        """An instance can be read as PROVISIONING though it is about to fail: no Seen, no `No`, until the operation has ended."""
        self.cloud.fails, self.cloud.looks_left, self.account.call_s = dict(insert=STOCKOUT), 10_000, 0.3
        began = time.monotonic()
        self.assertIn("under way", self.unclear(self.create))
        self.assertEqual(self.account.get("dcp-big-7", ZONE).power, "starting")
        self.assertLess(time.monotonic() - began, 1.5)
        restarted = self.open()
        restarted.call_s = 0.3
        self.unclear(self.create, account=restarted)
        self.assertEqual(len(self.inserts()), 1)
        self.cloud.ops[0]["_left"] = 4
        self.refuses("unavailable", self.create, account=self.open())
        self.assertEqual(len(self.inserts()), 1)

    def test_an_insert_seen_neither_here_nor_there(self):
        """Begun by a request whose answer was lost, and listed nowhere yet: the same id finds it."""
        self.cloud.looks_left = 3
        self.cloud.trouble("POST", "/instances$", "drop-after")
        self.unclear(self.create)
        self.cloud.trouble("GET", "/operations$", "answer", status=200, body=dict(kind="compute#operationList"))
        self.cloud.trouble("GET", "/instances/", "answer", status=404, body=error(404, "notFound", f"The resource 'projects/proj/zones/{ZONE}/instances/dcp-big-7' was not found")[1])
        self.assertEqual(self.create().power, "on")
        self.assertEqual((len(self.inserts()), len(self.cloud.ops)), (2, 1))

    def test_one_id_until_the_cloud_has_said_that_it_failed(self):
        self.cloud.trouble("POST", "/instances$", "drop-before", times=2)
        self.unclear(self.create)
        self.unclear(self.create, metadata={"devcloud-join": "k2"}, user_data="#!/bin/sh\n: k2\n")
        self.cloud.fails = dict(insert=STOCKOUT)
        self.refuses("unavailable", self.create)
        self.refuses("unavailable", self.create)
        a, b, c, d = (r[2]["requestId"] for r in self.inserts())
        self.assertEqual((a, b), (b, c))
        self.assertNotEqual(c, d)

    def test_a_refusal_that_the_lost_request_itself_has_caused(self):
        ask = self.account.ask

        def late(clock, method, url, body=None, **query):
            if method == "POST" and url.endswith("/instances"):
                self.cloud.looks_left = 2
                self.cloud.insert(ZONE, body, "another")
                return error(403, "quotaExceeded", QUOTA[1])
            return ask(clock, method, url, body, **query)
        self.account.ask = late
        self.assertEqual(self.create().power, "on")

    def test_the_wait_survives_what_befalls_its_questions(self):
        self.cloud.looks_left = 2
        for how in ("drop-before", "cut"):
            self.cloud.trouble("GET", "/operations/", how)
        self.cloud.trouble("GET", "/operations/", "answer", status=503, body=b"")
        self.assertEqual(self.create().power, "on")

    def test_a_machine_that_may_not_stay(self):
        self.cloud.instance("dcp-big-7", labels=LABELS, status="PROVISIONING")
        self.unclear(self.create)                   # no operation to be seen that makes it
        self.cloud.fails = dict(insert=STOCKOUT)
        self.cloud.op("insert", ZONE, "dcp-big-7")
        self.cloud.instance("dcp-big-7", labels=LABELS, status="STOPPING")
        self.unclear(self.create)                   # being cleared away
        self.cloud.instance("dcp-big-7", labels=LABELS, status="TERMINATED")
        self.assertEqual(self.create().power, "off")

    def test_another_changes_name(self):
        self.cloud.instance("dcp-big-7", labels={"devcloud-change": "6"})
        self.refuses("invalid", self.create)

    def test_made_and_gone(self):
        self.cloud.trouble("GET", "/instances/", "answer", times=3, status=404, body=error(404, "notFound", f"The resource 'projects/proj/zones/{ZONE}/instances/dcp-big-7' was not found")[1])
        self.unclear(self.create)


class Look(GceCase):
    def test_get(self):
        self.assertIsNone(self.account.get("m", ZONE))
        i = self.cloud.instance("m")
        for status, power in dict(PROVISIONING="starting", STAGING="starting", REPAIRING="starting", RUNNING="on", PENDING_STOP="stopping", STOPPING="stopping",
                                  TERMINATED="off", STOPPED="off", SUSPENDING="suspended", SUSPENDED="suspended").items():
            i["status"] = status
            self.assertEqual(self.account.get("m", ZONE).power, power)
        i["status"] = "NEW_WORD"
        self.unclear(self.account.get, "m", ZONE)

    def test_gone_only_on_its_word(self):
        for status, body in [*NO_ANSWER, error(404, "notFound", "The resource 'projects/proj' was not found"), error(404, "notFound", "Unknown zone."),
                             error(403, "forbidden"), (200, {}), (404, dict(message="no route"))]:
            with self.subTest(status=status, body=body):
                self.cloud.trouble("GET", "/instances/", "answer", status=status, body=body)
                self.unclear(self.account.get, "m", ZONE)

    def test_not_gone_while_it_is_being_made(self):
        self.cloud.looks_left = 5
        self.cloud.op("insert", ZONE, "m")
        self.unclear(self.account.get, "m", ZONE)
        self.unclear(self.account.delete, "m", ZONE)

    def test_list(self):
        for n in range(5):
            self.cloud.instance(f"m{n}", zone=("z-east1-c", ZONE)[n % 2], labels={"devcloud-pool": "p"})
        self.cloud.instance("x", labels={"devcloud-pool": "q"})
        self.cloud.per_page = 2
        self.assertEqual(sorted(s.name for s in self.account.list("devcloud-pool", "p")), [f"m{n}" for n in range(5)])
        self.assertEqual(self.account.list("devcloud-pool", "none"), [])
        self.assertEqual({r[2]["returnPartialSuccess"] for r in self.cloud.asked("GET", "aggregated")}, {"false"})

    def test_list_all_or_nothing(self):
        for n in range(3):
            self.cloud.instance(f"m{n}", labels={"devcloud-pool": "p"})
        self.cloud.per_page = 2
        whole = dict(kind="compute#instanceAggregatedList", items={f"zones/{ZONE}": dict(instances=[self.cloud.instances[ZONE, "m0"]])}, nextPageToken="2")
        for status, body in [*NO_ANSWER, (200, {}), (200, dict(whole, unreachables=["zones/z-west1-a"])),
                             (200, dict(whole, warning=dict(code="UNREACHABLE", message="some"))),
                             (200, dict(whole, items={**whole["items"], "zones/z-west1-a": dict(warning=dict(code="PARTIAL_SUCCESS"))}))]:
            for before in (0, 1):       # on the first page, and on the second
                with self.subTest(status=status, body=body, before=before):
                    if before:
                        self.cloud.trouble("GET", "aggregated", "answer", status=200, body=whole)
                    self.cloud.trouble("GET", "aggregated", "answer", status=status, body=body)
                    self.unclear(self.account.list, "devcloud-pool", "p")
                    self.assertFalse(any(t.times for t in self.cloud.troubles))


class Change(GceCase):
    def setUp(self):
        super().setUp()
        self.machine = self.cloud.instance("m", status="TERMINATED", metadata=dict(fingerprint="f0", items=[dict(key="user-data", value="u"), dict(key="devcloud-join", value="old")]))

    def pairs(self):
        return {i["key"]: i["value"] for i in self.machine["metadata"]["items"]}

    def test_start_sets_the_metadata_first(self):
        self.cloud.conflicts, self.cloud.looks_left = 2, 2
        self.account.start("m", ZONE, {"devcloud-join": "new"})
        self.assertEqual(self.pairs(), {"user-data": "u", "devcloud-join": "new", "other1": "1", "other0": "1"})
        self.assertEqual(self.machine["status"], "RUNNING")
        done = [o["operationType"] for o in self.cloud.ops]
        self.assertEqual(done, ["setMetadata", "start"])
        self.account.start("m", ZONE, {"devcloud-join": "new"})
        self.assertEqual(len(self.cloud.ops), 2)

    def test_a_conflict_in_the_operation(self):
        self.cloud.fails = dict(setMetadata=("CONDITION_NOT_MET", "fingerprint"))
        self.account.step_s = 0.05
        self.account.call_s = 0.3
        self.unclear(self.account.start, "m", ZONE, {"devcloud-join": "newer"})
        self.assertGreater(len(self.cloud.ops), 1)
        self.cloud.fails = dict(setMetadata=("INVALID_USAGE", "too long"))
        self.refuses("unavailable", self.account.start, "m", ZONE, {"devcloud-join": "newer"})
        self.assertEqual(self.machine["status"], "TERMINATED")

    def test_a_start_without_capacity(self):
        self.cloud.fails, self.cloud.looks_left = dict(start=STOCKOUT), 2
        self.refuses("unavailable", self.account.start, "m", ZONE, {})
        self.cloud.fails = dict(start=QUOTA)
        self.refuses("quota", self.account.start, "m", ZONE)
        self.cloud.fails = {}
        self.account.start("m", ZONE)

    def test_a_start_taken_up_again(self):
        self.cloud.fails, self.cloud.looks_left, self.account.call_s = dict(start=STOCKOUT), 10_000, 0.3
        self.unclear(self.account.start, "m", ZONE)
        self.assertEqual(self.account.get("m", ZONE).power, "starting")
        self.cloud.ops[-1]["_left"] = 3
        self.refuses("unavailable", self.open().start, "m", ZONE, {"devcloud-join": "another"})     # its end first, then what else is asked
        self.assertEqual(self.pairs()["devcloud-join"], "old")
        self.assertEqual(len(self.cloud.asked("POST", "/start$")), 1)

    def test_a_start_of_one_that_is_stopping(self):
        self.machine["status"] = "RUNNING"
        self.cloud.looks_left = 1
        self.account.stop("m", ZONE)
        self.cloud.show(self.cloud.ops[0])
        self.account.start("m", ZONE)
        self.assertEqual(self.machine["status"], "RUNNING")
        self.machine["status"], self.account.call_s = "STOPPING", 0.2
        self.unclear(self.account.start, "m", ZONE)

    def test_what_is_so_already(self):
        self.account.stop("m", ZONE)
        self.machine["status"] = "RUNNING"
        self.account.start("m", ZONE, {})
        self.account.stop("none", ZONE)
        self.account.delete("none", ZONE)
        self.assertEqual(self.cloud.ops, [])
        self.refuses("invalid", self.account.start, "none", ZONE)

    def test_stop_and_delete(self):
        self.machine.update(status="RUNNING", disks=[dict(type="SCRATCH")])
        self.cloud.looks_left = 5
        self.account.stop("m", ZONE)
        self.assertEqual(self.cloud.asked("POST", "/stop$")[0][2], dict(discardLocalSsd="true"))
        self.assertEqual(self.account.get("m", ZONE).power, "stopping")
        self.cloud.trouble("DELETE", "", "answer", status=400, body=error(400, "resourceNotReady")[1])
        self.unclear(self.account.delete, "m", ZONE)
        self.cloud.trouble("DELETE", "", "answer", status=403, body=error(403, "forbidden")[1])
        self.refuses("invalid", self.account.delete, "m", ZONE)
        self.cloud.looks_left = 0
        self.cloud.trouble("DELETE", "", "drop-after")
        self.unclear(self.account.delete, "m", ZONE)
        self.account.delete("m", ZONE)
        self.assertIsNone(self.account.get("m", ZONE))


class Token(GceCase):
    def test_signed_and_kept(self):
        self.account.get("m", ZONE)
        self.account.get("m", ZONE)
        [(data, signature, claims)] = self.cloud.tokens
        self.assertEqual((claims["iss"], claims["aud"]), ("pool@proj.example", f"{self.cloud.url}/token"))
        state = pathlib.Path(self.state)
        (state / "sig").write_bytes(signature)
        (state / "key").write_text(KEY)
        subprocess.run(["openssl", "dgst", "-sha256", "-prverify", state / "key", "-signature", state / "sig"], input=data, check=True, capture_output=True)

    def test_a_token_withdrawn(self):
        self.account.get("m", ZONE)
        self.cloud.trouble("GET", "/instances/", "answer", status=401, body=error(401, "authError")[1])
        self.assertIsNone(self.account.get("m", ZONE))
        self.assertEqual(len(self.cloud.tokens), 2)
        self.cloud.trouble("GET", "/instances/", "answer", times=2, status=401, body=error(401, "authError")[1])
        self.unclear(self.account.get, "m", ZONE)

    def test_no_secret_in_any_error(self):
        middle = KEY.splitlines()[5]
        self.cloud.trouble("POST", "/token", "answer", status=400, body=dict(error="invalid_grant", error_description="Invalid JWT Signature."))
        self.cloud.trouble("POST", "/instances$", "answer", status=400, body=error(400, "invalid", "not access-1")[1])
        broken = self.open()
        broken._key = KEY[:300]

        def never():
            open_account("gce", self.secret()[:-20], {}, self.state)
        for act in (self.create, self.create, lambda: self.create(account=broken), never):
            try:
                act()
            except (No, NotKnown, ValueError) as e:
                while e is not None:
                    text = repr(e) + repr(getattr(e, "doc", "")) + "".join(traceback.format_exception(type(e), e, e.__traceback__))
                    for secret in (middle, "access-1"):
                        self.assertNotIn(secret, text)
                    e = e.__context__
            else:
                self.fail("no error")
        self.assertNotIn(middle, repr(self.account))


def sku(text, price, unit="h", regions=("z-east1",), usage="OnDemand", free=False):
    rate = dict(unitPrice=dict(units=str(int(price)), nanos=round(price % 1 * 1e9)))
    return dict(description=text, category=dict(usageType=usage), serviceRegions=list(regions), pricingInfo=[dict(pricingExpression=dict(
        usageUnit=unit, tieredRates=[*([dict(unitPrice=dict(units="0", nanos=0))] if free else []), rate]))])


class Price(GceCase):
    def setUp(self):
        super().setUp()
        # Sentences of Google's public SKU pages (2026-12-27), with prices of our own.
        self.cloud.skus = [
            sku("C4D Instance Core running in Iowa", 0.04), sku("C4D Instance Ram running in Iowa", 0.004, "GiBy.h"),
            sku("C4D Instance Core running in Paris", 9, regions=["z-west1"]), sku("C4D Sole Tenancy Instance Core running in Iowa", 9),
            sku("Sole Tenancy Premium for C4D Sole Tenancy Instance Core running in Iowa", 9), sku("Commitment v1: C4D Cpu in Iowa for 1 Year", 9, usage="Commit1Yr"),
            sku("Spot Preemptible C4D Instance Core running in Iowa", 0.01, usage="Preemptible"),
            sku("Spot Preemptible C4D Instance Ram running in Iowa", 0.001, "GiBy.h", usage="Preemptible"),
            sku("Hyperdisk Balanced Capacity in Iowa", 0.073, "GiBy.mo"), sku("Hyperdisk Balanced IOPS in Iowa", 0.00365, "mo"),
            sku("Hyperdisk Balanced Throughput in Iowa", 0.0365, "mo"), sku("Hyperdisk Balanced High Availability Capacity in Iowa", 9, "GiBy.mo"),
            sku("Balanced PD Capacity in Iowa", 0.1022, "GiBy.mo"), sku("Regional Balanced PD Capacity in Iowa", 9, "GiBy.mo"),
            sku("External IP Charge on a Standard VM", 0.006, free=True, regions=["global"]), sku("External IP Charge on a Spot Preemptible VM", 0.003, usage="Preemptible", regions=["global"]),
            sku("G2 Instance Core running in Iowa", 0.02), sku("G2 Instance Ram running in Iowa", 0.002, "GiBy.h"),
            sku("Nvidia L4 GPU running in Iowa", 0.5), sku("Nvidia L4 GPU attached to Spot Preemptible VMs running in Iowa", 0.2, usage="OnDemand"),
            sku("Spot Preemptible G2 Instance Core running in Iowa", 0.01, usage="Preemptible"), sku("Spot Preemptible G2 Instance Ram running in Iowa", 0.001, "GiBy.h", usage="Preemptible"),
            sku("Reserved Nvidia L4 GPU running in Iowa", 9), sku("N2 Custom Instance Core running in Iowa", 0.03), sku("N2 Custom Instance Ram running in Iowa", 0.003, "GiBy.h"),
            sku("N2 Custom Extended Instance Ram running in Iowa", 9, "GiBy.h"), sku("E2 Instance Core running in Iowa", 0.02), sku("E2 Instance Ram running in Iowa", 0.003, "GiBy.h"),
            sku("C3 Instance Core running in Iowa", 0.03), sku("C3 Instance Ram running in Iowa", 0.003, "GiBy.h"), sku("SSD backed Local Storage in Iowa", 0.073, "GiBy.mo")]

    def test_prices(self):
        hyper = 300 * 0.0001 + 1800 * 0.000005 + 450 * 0.00005          # 6 IOPS and 1.5 MiB/s a GB beyond the free ones
        pd = 100 * 0.00014
        for asked, on, off in [(("c4d-standard-8", ZONE, False, 300), 8 * 0.04 + 31 * 0.004 + hyper + 0.006, hyper),
                               (("c4d-standard-8", ZONE, True, 300), 8 * 0.01 + 31 * 0.001 + hyper + 0.003, hyper),
                               (("g2-standard-4", ZONE, False, 100), 4 * 0.02 + 16 * 0.002 + 0.5 + pd + 0.006, pd),
                               (("g2-standard-4", ZONE, True, 100), 4 * 0.01 + 16 * 0.001 + 0.2 + pd + 0.003, pd),
                               (("n2-custom-4-8192", ZONE, False, 100), 4 * 0.03 + 8 * 0.003 + pd + 0.006, pd),
                               (("e2-small", ZONE, False, 100), 0.5 * 0.02 + 2 * 0.003 + pd + 0.006, pd),
                               (("c3-standard-8-lssd", ZONE, False, 100), 8 * 0.03 + 32 * 0.003 + 750 * 0.0001 + pd + 0.006, pd)]:
            with self.subTest(asked):
                price = self.account.price(*asked)
                self.assertAlmostEqual(price["on"], on, 5)
                self.assertAlmostEqual(price["off"], off, 5)
                self.assertEqual(price["currency"], "USD")
        for asked in (("c3-standard-8-lssd", ZONE, True, 100), ("c4d-standard-8", "z-north1-a", False, 100), ("none-1", ZONE, False, 100), ("c4a-standard-8", ZONE, False, 9)):
            self.assertIsNone(self.account.price(*asked))
        read = len(self.cloud.asked("GET", "skus"))
        self.assertEqual(self.open().price("e2-small", ZONE, False, 100), self.account.price("e2-small", ZONE, False, 100))
        self.assertEqual(len(self.cloud.asked("GET", "skus")), read)

    def test_a_catalog_that_cannot_be_read(self):
        self.cloud.trouble("GET", "skus", "answer", times=99, **dict(zip(("status", "body"), error(403, "SERVICE_DISABLED", "Cloud Billing API has not been used"))))
        self.assertEqual([self.account.price("c4d-standard-8", ZONE, False, 100) for _ in range(3)], [None] * 3)
        self.assertEqual(len(self.cloud.asked("GET", "skus")), 1)

    def test_a_catalog_cut_short_is_not_kept(self):
        self.cloud.trouble("GET", "skus", "answer", status=200, body=dict(skus=self.cloud.skus[:3], nextPageToken="3"))
        self.cloud.trouble("GET", "skus", "cut")
        self.assertIsNone(self.account.price("c4d-standard-8", ZONE, False, 100))
        self.assertIsNotNone(self.open().price("c4d-standard-8", ZONE, False, 100))

    def test_sentences(self):
        for text, key in {"N1 Predefined Instance Core running in X": "on/n1 core", "Custom Instance Ram running in X": "on/n1-custom ram",
                          "Compute optimized Core running in X": "on/c2 core", "Spot Preemptible Compute optimized Instance Ram running in X": "spot/c2 ram",
                          "M3 Memory-optimized Instance Core running in X": "on/m3 core", "N2D AMD Custom Instance Core running in X": "on/n2d-custom core",
                          "C4A Arm Instance Ram running in X": "on/c4a ram", "A3Ultra Instance Core running in X": "on/a3ultra core",
                          "Spot Preemptible C4 Instance Local SSD running in X": "spot/c4 local ssd", "SSD backed Local Storage attached to Spot Preemptible VMs running in X": "spot/local ssd",
                          "Nvidia Tesla A100 80GB GPU attached to Spot Preemptible VMs running in X": "spot/card A100 80GB", "Nvidia Tesla A100 GPU running in X": "on/card A100",
                          "Spot Preemptible A4 Nvidia B200 (1 gpu slice) running in X": "spot/card B200", "RTX 6000 96GB attached to Spot Preemptible VMs running in X": "spot/card RTX 6000 96GB",
                          "H200 141GB GPU running in X": "on/card H200 141GB", "Memory Optimized Upgrade Premium for Memory-optimized Instance Core running in X": None,
                          "vGPU G4 Instance Local SSD running in X": None, "N2 Sole Tenancy Instance RAM running in X": None, "Small Instance with 1 VCPU running in X": None}.items():
            rates = {}
            add_rate(rates, sku(text, 1))
            self.assertEqual(list(rates), [key] if key else [], text)


if __name__ == "__main__":
    unittest.main()
