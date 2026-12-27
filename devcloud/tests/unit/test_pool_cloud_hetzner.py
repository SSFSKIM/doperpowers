"""The pool's Hetzner provider against a stand-in for its API: what is a refusal, what is not known, and that nothing is made twice."""

import pathlib
import time
import traceback
import unittest

from pool_cloud_standin import LOST, NO_ANSWER, Cloud, CloudCase
from pool.coord.cloud import No, NotKnown, open_account

TOKEN = "token-that-nobody-may-see"
LABELS = {"devcloud-pool": "p", "devcloud-role": "worker", "devcloud-kind": "small", "devcloud-change": "7"}


def error(status, code, message="no", **more):
    return status, dict(error=dict(code=code, message=message, **more))


class Hetzner(Cloud):
    def __init__(self):
        super().__init__()
        self.servers, self.actions, self.next = {}, {}, 100
        self.refuse = None          # what a create answers
        self.create_fails = False   # its action ends in an error, and the server goes
        self.looks_left = 0         # how many times an action is still running when looked at
        self.per_page = 50
        self.images = [dict(id=1, name="ubuntu-24.04", type="system", architecture="x86", description="Ubuntu 24.04"),
                       dict(id=2, name="ubuntu-24.04", type="system", architecture="arm", description="Ubuntu 24.04"),
                       dict(id=8, name=None, type="snapshot", architecture="x86", description="built"),
                       dict(id=9, name=None, type="snapshot", architecture="x86", description="built")]

    def id(self):
        self.next += 1
        return self.next

    def action(self, command, server, then=lambda: None, fails=False):
        a = dict(id=self.id(), command=command, status="running", error=None, server=server, left=self.looks_left, then=then, fails=fails)
        self.actions[a["id"]] = a
        return self.show(a)

    def show(self, a):
        if a["status"] == "running":
            if a["left"] <= 0:
                a["status"] = "error" if a["fails"] else "success"
                a["error"] = dict(code="action_failed", message="it did not work") if a["fails"] else None
                a["then"]()
            a["left"] -= 1
        return {k: v for k, v in a.items() if k in ("id", "command", "status", "error")}

    def server(self, name, **more):
        s = dict(id=self.id(), name=name, status="running", created="2026-12-27T01:02:03+00:00", labels={}, location=dict(name="hel1"),
                 server_type=dict(name="cpx12"), public_net=dict(ipv4=dict(ip="192.0.2.7")))
        s.update(more)
        self.servers[s["id"]] = s
        return s

    def page(self, key, items, query):
        per, page = min(int(query.get("per_page", 25)), self.per_page), int(query.get("page", 1))
        more = page * per < len(items)
        return 200, {key: items[(page - 1) * per:page * per],
                     "meta": dict(pagination=dict(page=page, per_page=per, next_page=page + 1 if more else None, total_entries=len(items)))}

    def answer(self, method, path, query, body, headers):
        if headers["Authorization"] != f"Bearer {TOKEN}":
            return error(401, "unauthorized", "unable to authenticate")
        parts = path.strip("/").split("/")
        if method == "GET":
            if path == "/servers":
                found = sorted(self.servers.values(), key=lambda s: s["id"])
                if "name" in query:
                    found = [s for s in found if s["name"] == query["name"]]
                if "label_selector" in query:
                    key, value = query["label_selector"].split("==")
                    found = [s for s in found if s["labels"].get(key) == value]
                return self.page("servers", found, query)
            if parts[0] == "servers" and parts[2] == "actions":
                return 200, dict(actions=[self.show(a) for a in self.actions.values() if a["server"] == int(parts[1])])
            if parts[0] == "actions":
                return 200, dict(action=self.show(self.actions[int(parts[1])]))
            if path == "/server_types":
                return 200, dict(server_types=[dict(name="cpx12", disk=40, architecture="x86")] if query["name"] == "cpx12" else
                                 [dict(name="cax11", disk=40, architecture="arm")] if query["name"] == "cax11" else [])
            if path == "/images":
                return self.page("images", [i for i in self.images if all(i[k] == query[k] for k in ("name", "type", "architecture") if k in query)], query)
            if path == "/pricing":
                def cost(net):
                    return [dict(location="hel1", price_hourly=dict(net=net, gross="99"), price_monthly=dict(net="99", gross="99"))]
                return 200, dict(pricing=dict(currency="EUR", server_types=[dict(name="cpx12", prices=cost("0.0100000"))],
                                              primary_ips=[dict(type="ipv6", prices=cost("0")), dict(type="ipv4", prices=cost("0.0008"))]))
        if method == "POST" and path == "/servers":
            if any(s["name"] == body["name"] for s in self.servers.values()):
                return error(409, "uniqueness_error", "server name is already used")
            if self.refuse:
                return self.refuse
            s = self.server(body["name"], labels=body["labels"], status="initializing", location=dict(name=body["location"]),
                            server_type=dict(name=body["server_type"]))
            then = (lambda: self.servers.pop(s["id"])) if self.create_fails else (lambda: s.update(status="starting"))
            return 201, dict(server=s, action=self.action("create_server", s["id"], then, self.create_fails), next_actions=[],
                             root_password="a-root-password")
        s = self.servers.get(int(parts[1]))
        if s is None:
            return error(404, "not_found", "server not found")
        if method == "DELETE":
            del self.servers[s["id"]]
            return 200, dict(action=self.action("delete_server", s["id"]))
        to = dict(poweron="running", poweroff="off", shutdown=s.get("obeys", "off"))[parts[3]]
        return 201, dict(action=self.action(parts[3], s["id"], lambda: s.update(status=to)))


class HetznerCase(CloudCase):
    Standin = Hetzner

    def setUp(self):
        super().setUp()
        self.account = self.open()

    def open(self, token=TOKEN, **vars):
        account = open_account("hetzner", token, vars, self.state)
        account.API, account.step_s, account.call_s = self.cloud.url, 0.01, 2
        return account

    def create(self, name="dcp-small-7", place="hel1", account=None, **more):
        asked = dict(type="cpx12", spot=False, disk_gb=None, image=None, labels=LABELS, user_data="#!/bin/sh\n", metadata={})
        return (account or self.account).create(name, place, **{**asked, **more})


class Create(HetznerCase):
    def test_a_server(self):
        self.cloud.looks_left = 2
        seen = self.create()
        self.assertEqual((seen.name, seen.place, seen.power, seen.labels, seen.type, seen.spot, seen.started, seen.address, seen.made),
                         ("dcp-small-7", "hel1", "starting", LABELS, "cpx12", False, None, "192.0.2.7", 1798333323))
        [(_, _, _, body)] = self.cloud.asked("POST", "^/servers$")
        self.assertEqual((body["image"], body["user_data"], body["labels"]), ("1", "#!/bin/sh\n", LABELS))
        self.assertNotIn("ssh_keys", body)

    def test_again_is_the_same_server(self):
        first = self.create(metadata={"devcloud-join": "k1"})
        self.assertEqual(self.create(metadata={"devcloud-join": "k2"}), first)
        self.assertEqual(self.create(place="fsn1").place, "hel1")
        self.assertEqual(len(self.cloud.asked("POST", "^/servers$")), 1)

    def test_an_answer_that_never_came(self):
        for n, how in enumerate(LOST):
            with self.subTest(how):
                self.cloud.trouble("POST", "^/servers$", how)
                self.unclear(self.create, f"dcp-small-{n}")
                self.assertEqual(self.create(f"dcp-small-{n}").name, f"dcp-small-{n}")
        self.assertEqual(len(self.cloud.servers), len(LOST))

    def test_no_answer_is_no_refusal(self):
        for status, body in [*NO_ANSWER, error(409, "conflict"), error(423, "locked"), error(422, "service_error"), error(401, "unauthorized"),
                             (201, dict(server={})), (403, b"<html>"), (404, dict(message="no route"))]:
            for method, path in (("POST", "^/servers$"), ("GET", "^/servers$"), ("GET", "^/server_types"), ("GET", "^/images")):
                with self.subTest(status=status, body=body, path=path):
                    self.account = self.open()
                    self.cloud.trouble(method, path, "answer", status=status, body=body)
                    self.unclear(self.create)
                    self.cloud.troubles.clear()
        self.assertEqual(self.cloud.servers, {})

    def test_refusals(self):
        for refuse, kind in [(error(403, "resource_limit_exceeded", "server limit exceeded"), "limit"),
                             (error(412, "resource_unavailable", "error during placement"), "unavailable"),
                             (error(422, "placement_error"), "unavailable"),
                             (error(422, "invalid_input", "unsupported location for server type"), "unavailable"),
                             (error(422, "invalid_input", "invalid input in field 'name'"), "invalid"),
                             (error(403, "forbidden", "the token can only read"), "invalid")]:
            with self.subTest(refuse):
                self.cloud.refuse = refuse
                self.assertIn(refuse[1]["error"]["message"], self.refuses(kind, self.create))
        self.cloud.refuse = None
        self.create()

    def test_a_refusal_that_the_lost_request_itself_has_caused(self):
        """The limit is reached by the server that an earlier request, unheard of so far, has made in this moment."""
        ask = self.account.ask

        def late(clock, method, path, body=None, **query):
            if method == "POST" and path == "/servers":
                self.cloud.server(body["name"], labels=body["labels"])
                return error(403, "resource_limit_exceeded")
            return ask(clock, method, path, body, **query)
        self.account.ask = late
        self.assertEqual(self.create().power, "on")

    def test_the_name_is_taken(self):
        self.cloud.server("dcp-small-7", labels={"devcloud-change": "6"})
        self.refuses("invalid", self.create)
        # Taken, though a look for it finds nothing: not known, since it may be ours.
        self.cloud.trouble("GET", "^/servers$", "answer", times=2, status=200, body=dict(servers=[]))
        self.unclear(self.create)

    def test_a_creation_that_fails_later(self):
        self.cloud.create_fails, self.cloud.looks_left = True, 2
        self.assertIn("it did not work", self.refuses("unavailable", self.create))

    def test_a_creation_that_outlasts_the_call(self):
        self.cloud.looks_left, self.account.call_s = 10_000, 0.3
        began = time.monotonic()
        self.unclear(self.create)
        self.unclear(self.create)       # the same one, still under way
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(len(self.cloud.asked("POST", "^/servers$")), 1)
        next(iter(self.cloud.actions.values()))["left"] = 0
        self.assertEqual(self.create().power, "starting")

    def test_a_slow_cloud(self):
        self.account.call_s = 0.2
        self.cloud.trouble("GET", "^/servers$", "slow", seconds=0.4)
        self.unclear(self.create)
        self.cloud.trouble("GET", "^/servers$", "slow", seconds=3)
        began = time.monotonic()
        self.unclear(self.create)
        self.assertLess(time.monotonic() - began, 1.5)

    def test_what_hetzner_has_not(self):
        self.refuses("unavailable", self.create, spot=True)
        self.refuses("invalid", self.create, disk_gb=41)
        self.refuses("invalid", self.create, type="none")
        self.refuses("invalid", self.create, image="nobody's")
        self.assertEqual(self.cloud.servers, {})

    def test_images(self):
        for n, (wanted, type, image) in enumerate([("ubuntu-24.04", "cpx12", "1"), (None, "cax11", "2"), ("built", "cpx12", "9"), ("8", "cpx12", "8")]):
            self.create(f"m{n}", image=wanted, type=type, disk_gb=40, account=self.open(ssh_key="mine"))
            self.assertEqual((self.cloud.asked("POST", "^/servers$")[-1][3]["image"], self.cloud.asked("POST", "^/servers$")[-1][3]["ssh_keys"]),
                             (image, ["mine"]))


class Look(HetznerCase):
    def test_get(self):
        self.assertIsNone(self.account.get("m", "hel1"))
        s = self.cloud.server("m")
        for status, power in dict(initializing="starting", starting="starting", running="on", stopping="stopping", deleting="stopping", off="off").items():
            s["status"] = status
            self.assertEqual(self.account.get("m", "hel1").power, power)
        s["status"] = "unknown"
        self.unclear(self.account.get, "m", "hel1")

    def test_gone_only_on_its_word(self):
        self.cloud.server("m")
        for how in ("drop-before", "cut"):
            self.cloud.trouble("GET", "^/servers", how)
            self.unclear(self.account.get, "m", "hel1")
        for status, body in [*NO_ANSWER, error(404, "not_found"), error(401, "unauthorized"), (200, {}), (200, dict(servers=None)),
                             (200, dict(servers=[dict(name="other")]))]:
            with self.subTest(status=status, body=body):
                self.cloud.trouble("GET", "^/servers", "answer", status=status, body=body)
                self.unclear(self.account.get, "m", "hel1")

    def test_list_all_pages(self):
        for n in range(5):
            self.cloud.server(f"m{n}", labels={"devcloud-pool": "p"})
        self.cloud.server("x", labels={"devcloud-pool": "q"})
        self.cloud.per_page = 2
        self.assertEqual([s.name for s in self.account.list("devcloud-pool", "p")], [f"m{n}" for n in range(5)])
        self.assertEqual(self.account.list("devcloud-pool", "none"), [])

    def test_list_all_or_nothing(self):
        for n in range(5):
            self.cloud.server(f"m{n}", labels={"devcloud-pool": "p"})
        self.cloud.per_page = 2
        first = self.cloud.page("servers", sorted(self.cloud.servers.values(), key=lambda s: s["id"]), {})[1]
        for status, body in [*NO_ANSWER, (200, dict(servers=[])), (200, dict(first, servers=first["servers"][:1], meta=dict(
                pagination=dict(next_page=None, total_entries=5))))]:
            with self.subTest(status=status, body=body):
                self.cloud.trouble("GET", "^/servers", "answer", status=200, body=first)
                self.cloud.trouble("GET", "^/servers", "answer", status=status, body=body)
                self.unclear(self.account.list, "devcloud-pool", "p")
        # One goes while the pages are read: the next page then begins one further on.
        self.cloud.trouble("GET", "^/servers", "answer", status=200, body=first)
        self.cloud.servers.pop(min(self.cloud.servers))
        self.unclear(self.account.list, "devcloud-pool", "p")


class Change(HetznerCase):
    def test_start_and_stop(self):
        s = self.cloud.server("m", status="off")
        self.account.start("m", "hel1")
        self.account.start("m", "hel1", {})
        self.assertEqual((s["status"], len(self.cloud.asked("POST", "poweron"))), ("running", 1))
        self.account.stop("m", "hel1")
        self.account.stop("m", "hel1")
        self.assertEqual((s["status"], len(self.cloud.asked("POST", "shutdown")), self.cloud.asked("POST", "poweroff")), ("off", 1, []))
        s.update(status="running", obeys="running")
        self.account.call_s = 0.3
        self.account.stop("m", "hel1")
        self.assertEqual(s["status"], "off")
        self.refuses("invalid", self.account.start, "m", "hel1", dict(key="new"))
        self.refuses("invalid", self.account.start, "none", "hel1")
        self.account.stop("none", "hel1")

    def test_delete(self):
        self.cloud.server("m")
        self.cloud.trouble("DELETE", "", "answer", status=423, body=error(423, "locked")[1])
        self.unclear(self.account.delete, "m", "hel1")
        self.cloud.trouble("DELETE", "", "answer", status=423, body=error(423, "protected")[1])
        self.refuses("invalid", self.account.delete, "m", "hel1")
        self.cloud.trouble("DELETE", "", "drop-after")
        self.unclear(self.account.delete, "m", "hel1")
        self.account.delete("m", "hel1")
        self.assertEqual(self.cloud.servers, {})


class Rest(HetznerCase):
    def test_price(self):
        price = dict(on=0.0108, off=0.0108, currency="EUR")
        self.assertEqual(self.account.price("cpx12", "hel1", False, 40), price)
        for asked in (("cpx12", "fsn1", False), ("none", "hel1", False), ("cpx12", "hel1", True)):
            self.assertIsNone(self.account.price(*asked, 40))
        self.cloud.trouble("GET", "pricing", "answer", times=99, status=503, body=b"")
        self.assertEqual(self.open().price("cpx12", "hel1", False, 40), price)      # from the file
        self.assertEqual(len(self.cloud.asked("GET", "pricing")), 1)
        next(pathlib.Path(self.state).iterdir()).unlink()
        account = self.open()
        self.assertEqual([account.price("cpx12", "hel1", False, 40) for _ in range(3)], [None] * 3)
        self.assertEqual(len(self.cloud.asked("GET", "pricing")), 2)

    def test_flags(self):
        self.assertEqual((self.account.STOPS, self.account.BILLED_HOURLY, self.account.METADATA), (False, True, False))

    def test_the_token_shows_nowhere(self):
        for account, troubled in ((self.account, True), (self.open(TOKEN + "\nx"), False), (self.open(TOKEN + "x"), False)):
            for body in (error(422, "invalid_input", f"not {TOKEN}")[1], f"{TOKEN}".encode()):
                if troubled:
                    self.cloud.trouble("POST", "^/servers$", "answer", status=422, body=body)
                try:
                    self.create(account=account)
                except (No, NotKnown) as e:
                    seen = []
                    while e is not None:
                        seen += [repr(e), str(e), repr(e.args), "".join(traceback.format_exception(type(e), e, e.__traceback__))]
                        e = e.__context__
                    self.assertNotIn(TOKEN, "".join(seen))
                else:
                    self.fail("no error")
            self.assertNotIn(TOKEN, repr(account))


if __name__ == "__main__":
    unittest.main()
