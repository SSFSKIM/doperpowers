"""A machine that comes and goes, step by step. What a lying cloud does to it is tests/pool_growth.py's."""

import dataclasses
import http.client
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import unittest
from unittest import mock
import urllib.parse

import _path  # noqa: F401
from pool import wire
from pool.coord import boot, hosts
from pool.coord.cloud import No, Seen
from pool.coord.clouds import Clouds
from pool.coord.report import report
from pool.coord.server import Server
from pool.coord.store import Store
from test_pool_coord import Pool, attempt, ended

KIND = dict(name="big", account="a", type="t", places=["here", "there"], spot=True, cores=8, gb=16, projects=["test"], idle=600, delete_after=7200)
UP = dict(os="linux", arch="arm64", cores=8, gb=16, reserve_gb=2, disk_gb=100, serve="http://10.0.0.9:8791", gpus=[], leaves=True)


class Cloud:
    STOPS, BILLED_HOURLY, METADATA = True, False, True

    def __init__(self, clock):
        self.clock, self.machines, self.asked, self.no = clock, {}, [], set()

    def create(self, name, place, type, spot, disk_gb, image, labels, user_data, metadata):
        self.asked.append(("create", place, spot))
        if (place, spot) in self.no:
            raise No("unavailable", f"no room in {place}")
        self.script = user_data
        return self.machines.setdefault(name, Seen(name, place, "on", labels, self.clock(), self.clock(), spot, type, None))

    def get(self, name, place):
        return self.machines.get(name)

    def list(self, label, value):
        return [m for m in self.machines.values() if m.labels.get(label) == value]

    def start(self, name, place, metadata):
        self.asked.append(("start", name))
        self.machines[name].power, self.machines[name].started = "on", self.clock()

    def stop(self, name, place):
        self.asked.append(("stop", name))
        self.machines[name].power = "off"

    def delete(self, name, place):
        self.asked.append(("delete", name))
        self.machines.pop(name, None)

    def price(self, type, place, spot, disk_gb):
        return dict(on=.5 if spot else 1.5, off=.05, currency="USD")


class Fleet(Pool):
    def setUp(self):
        super().setUp()
        self.store.machine(dict(state="gone"), "one")
        self.cloud = Cloud(lambda: self.now)
        self.manage()

    def open(self, name, backup=None):
        super().open(name, backup)
        self.store.planner = None
        from pool.coord.plan import plan
        self.store.planner = plan
        self.store.url = "http://coordinator:8733"

    def manage(self, vars={}, **kind):
        self.clouds = Clouds(self.store, lambda *a: self.cloud, lambda secret: "tskey-once", clock=lambda: self.now)
        self.clouds.set(dict(ssh_keys=["ssh-ed25519 KEY"], tailnet="s", accounts=[dict(name="a", provider="p", secret="hidden", vars=vars)],
                             kinds=[KIND | kind]))

    def go(self, seconds=5, *attempts, **fields):
        """Time passes in steps of five seconds; the machine there is reports, unless it is off."""
        for _ in range(int(seconds // 5)):
            self.now += 5
            self.store.tick()
            self.clouds.step("a")
            for m in self.cloud.machines.values():
                if m.power == "on" and self.now - m.started >= 60 and fields.get("up", True):
                    self.report(*attempts, machine=m.name, **dict(facts=UP) | {k: v for k, v in fields.items() if k != "up"})
            self.store.shape()

    def machine(self):
        [m] = [m for m in self.store.machines() if m["state"] != "gone"]
        return m

    def brought_up(self):
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(80)
        m = self.machine()
        self.assertEqual((m["power"]["is"], self.states(job)), ("on", ["granted"]))
        [g] = self.wait(m["name"])["grants"]
        return m["name"], g


class Hosts(Fleet):
    """Agents' hosts in the pool's accounts, which the VM driver makes and ends."""

    def host(self, name, made, power="on", **labels):
        self.cloud.machines[name] = Seen(name, "here", power, {"devcloud": "vm", "devcloud-creator": "abc123", "devcloud-lifetime": "keep"} | labels, made, made, False, "h", None, 50)

    def lines(self):
        return [(r["name"], r["since"], r["until"], r["is"]) for r in self.store._run("SELECT * FROM host_spans ORDER BY since,name")]

    def look(self):
        self.now += 60
        self.clouds.step("a")

    def test_they_are_listed_and_priced_and_never_touched(self):
        begin = self.now
        self.host("dc-one", int(begin) - 7200)
        self.host("dc-off", int(begin) - 7200, "off", **{"devcloud-expires": "2000000000"})
        self.look()
        self.assertEqual(self.lines(), [("dc-one", int(begin) - 7200, None, "on"), ("dc-off", begin + 60, None, "off")])
        off, one = hosts.listed(self.store)
        self.assertEqual((one["owner"], one["type"], one["is"], one["price"]["on"], one["expires"], off["expires"]), ("abc123", "h", "on", 1.5, None, 2000000000))
        self.host("dc-one", int(begin) - 7200, **{"devcloud-creator": "def456"})        # handed to another thread
        self.look()
        self.assertEqual([h["owner"] for h in hosts.listed(self.store)], ["abc123", "def456"])
        self.cloud.machines["dc-one"].power = "off"
        self.look()
        self.cloud.machines["dc-one"].power, self.cloud.machines["dc-one"].started = "on", int(begin)
        self.look()
        with mock.patch.object(self.cloud, "list", side_effect=OSError), mock.patch("builtins.print"):
            self.look()                                 # not known is not gone
        self.assertEqual(len(hosts.listed(self.store)), 2)
        del self.cloud.machines["dc-one"]
        self.look()
        self.assertEqual([line[1:] for line in self.lines() if line[0] == "dc-one"], [
            (int(begin) - 7200, begin + 180, "on"), (begin + 180, begin + 240, "off"), (begin + 240, begin + 360, "on")])
        self.assertEqual(([h["name"] for h in hosts.listed(self.store)], self.cloud.asked, [m["name"] for m in self.store.machines() if m["state"] != "gone"]),
                         (["dc-off"], [], []))

    def test_a_new_price_is_none_of_the_past_and_an_account_that_goes_is_no_longer_looked_at(self):
        self.now = 1_800_003_600.0
        self.host("dc-one", int(self.now))
        self.cloud.price = lambda *a: None
        self.look()
        for price in (1.0, 2.0):
            self.cloud.price = lambda *a: dict(on=price, off=0, currency="EUR")
            self.look()
            self.now += 3480
            self.look()
        found = report(self.store, self.now - 7200, self.now)["hosts"][0]
        self.assertEqual((found["on_h"], found["cost"]), (2, {"EUR": 2.9833}))        # the new one from the look that found it
        self.clouds.set(dict(ssh_keys=[], tailnet="s", accounts=[], kinds=[]))
        self.assertEqual(hosts.listed(self.store), [])
        hosts.seen(self.store, "a", self.cloud.list("devcloud", "vm"), {})      # asked before that
        self.assertEqual(hosts.listed(self.store), [])

    def test_what_they_cost_is_told_beside_the_pool(self):
        self.now = 1_800_003_600.0
        self.host("dc-one", int(self.now) - 7200)
        self.look()
        self.now += 3600
        del self.cloud.machines["dc-one"]
        self.look()
        found = report(self.store, self.now - 3720, self.now)
        self.assertEqual((found["cost"], len(found["hosts"])), ({}, 1))
        h = found["hosts"][0]
        self.assertEqual((h["name"], h["owner"], h["on_h"], h["cost"], h["gone"]), ("dc-one", "abc123", 1.0333, {"USD": 1.55}, False))
        self.now += 3600
        self.assertTrue(report(self.store, self.now - 7200, self.now)["hosts"][0]["gone"])
        self.assertEqual(report(self.store, self.now - 1800, self.now)["hosts"], [])


class Life(Fleet):
    def test_a_machine_is_made_for_a_job_that_nothing_there_can_take(self):
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.assertEqual(self.store.job(job)["reason"]["kind"], "starting")
        self.go(10)
        m = self.machine()
        self.assertRegex(m["name"], r"^dcp-big-\d+$")
        self.assertEqual(self.store.job(job)["reason"]["machine"], m["name"])
        [there] = self.cloud.machines.values()
        self.assertEqual((there.labels["devcloud-role"], there.labels["devcloud-kind"], "devcloud" in there.labels), ("worker", "big", False))
        self.go(30)
        self.assertEqual(len(self.cloud.asked), 1)      # found, so it isn't asked for again
        self.go(60)
        self.assertEqual(self.states(job), ["granted"])
        self.assertEqual(self.machine()["ssh"], "dev@10.0.0.9")

    def test_background_work_gets_one_machine_and_others_theirs(self):
        aside = [self.submit(needs=dict(cores=8, gb=6), on=None, background=True, limit_s=3600) for _ in range(3)]
        self.go(80)
        self.assertEqual((self.states(*aside), len(self.cloud.machines)), (["queued"] * 3, 0))       # it may take room, not cost a machine yet
        self.now += 7200
        self.go(80)
        self.assertEqual(sorted(self.states(*aside)), ["granted", "queued", "queued"])
        self.assertEqual(len(self.cloud.machines), 1)
        job = self.submit(needs=dict(cores=8, gb=6), on=None, limit_s=3600)         # beside it: its processors are to be had
        self.go(5)
        self.assertEqual((self.states(job), len(self.cloud.machines)), (["granted"], 1))
        self.submit(needs=dict(cores=8, gb=6), on=None, limit_s=3600)
        self.go(10)
        self.assertEqual(len(self.cloud.machines), 2)

    def test_the_cheapest_place_is_asked_first(self):
        prices = {"here": .9, "there": .4, "new": None}
        self.cloud.price = lambda type, place, spot, disk_gb: prices[place] and dict(on=prices[place], off=.05, currency="USD")
        self.manage(places=["new", "here", "there"], slow=1.5)
        self.cloud.no = {("there", True), ("here", True)}
        self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(20)
        self.assertEqual([place for _, place, _ in self.cloud.asked], ["there", "here", "new"])
        [option] = self.store._options(self.now)
        self.assertAlmostEqual(option.price, .6)

    def test_offers_in_order_and_a_pause_when_none_is_to_be_had(self):
        self.cloud.no = {("here", True), ("there", True)}
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(20)
        self.assertEqual(self.cloud.asked, [("create", "here", True), ("create", "there", True), ("create", "here", False)])
        self.assertEqual(self.machine()["cloud"]["spot"], False)
        self.cloud.machines.clear()
        self.store.cancel(job)
        self.now += 5000
        self.cloud.asked, self.cloud.no = [], {(p, s) for p in KIND["places"] for s in (True, False)}
        self.go(60)
        other = self.submit(needs=dict(cores=8, gb=8), on=None)
        for _ in range(80):
            self.go(5)
            top = self.store.top()
            if top["kinds"][0]["paused_until"] and top["changes"][-1]["why"] == f"for job {other}":
                break
        self.assertIn("no room", top["kinds"][0]["error"])
        self.assertIn("no room", self.store.job(other)["reason"]["text"])
        asked = len(self.cloud.asked)
        self.go(20)
        self.assertEqual(len(self.cloud.asked), asked)
        self.cloud.no = set()
        self.go(600)
        self.assertEqual(self.states(other), ["granted"])

    def test_idle_asks_stops_starts_again_and_is_deleted_after_a_day_unused(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.assertEqual((leave["how"], self.machine()["power"]["is"]), ("stop", "leaving"))
        self.go(30)
        self.assertNotIn(("stop", name), self.cloud.asked)      # not before its runner's yes
        self.go(5, leaving=dict(change=leave["change"], ok=True, kept_until=None))
        self.go(40)
        self.assertEqual((self.machine()["power"]["is"], self.cloud.machines[name].power), ("off", "off"))
        again = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(100, incarnation="boot2/store")
        self.assertIn(("start", name), self.cloud.asked)
        self.assertEqual(self.states(again), ["granted"])
        self.store.cancel(again)
        self.assertEqual(self.wait(name, "boot2/store")["stop"], [[again, 1]])
        self.go(10, dict(job=again, attempt=1, state="refused", why="stopped", log_bytes=0), incarnation="boot2/store")
        self.go(620, incarnation="boot2/store")
        leave = self.wait(name, "boot2/store")["leave"]
        self.go(5, incarnation="boot2/store", leaving=dict(change=leave["change"], ok=True, kept_until=self.now + 9000))
        self.go(8000)
        self.assertEqual(self.machine()["power"]["is"], "off")
        self.go(1200)
        self.assertEqual((self.cloud.machines, [m["state"] for m in self.store.machines()]), ({}, ["gone", "gone"]))

    def test_where_nobody_pays_none_is_let_go_since_none_would_come_back(self):
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now - 3600)
        name, g = self.brought_up()
        self.assertFalse(list(self.store._run("SELECT * FROM unpaid")))         # since one started
        self.cloud.create = mock.Mock(side_effect=No("unpaid", "no billing"))
        more = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(30, attempt(g))
        self.assertTrue(self.cloud.create.called)
        self.store.cancel(more)
        self.go(10, ended(g))
        self.go(1200)
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.now += 6 * 3600
        self.go(100)
        leave = self.wait(name)["leave"]
        self.store._run("INSERT OR REPLACE INTO unpaid VALUES('p',?)", self.now)        # a refusal comes while it hands over
        self.go(5, leaving=dict(change=leave["change"], ok=True, kept_until=None))
        self.go(60)
        self.assertEqual((self.machine()["power"]["is"], self.cloud.machines[name].power), ("on", "on"))

    def test_once_the_refusal_is_old_one_that_is_off_is_started_to_see(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        self.go(5, leaving=dict(change=self.wait(name)["leave"]["change"], ok=True, kept_until=None))
        self.go(60)
        start, self.cloud.start = self.cloud.start, mock.Mock(side_effect=No("unpaid", "no billing"))
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now)
        self.now += 5 * 3600                # past its time to be deleted
        self.go(60)
        self.assertEqual((self.cloud.start.call_count, self.machine()["power"]["is"]), (0, "off"))
        self.now += 3600
        self.go(3600)
        self.assertEqual((self.cloud.start.call_count, self.machine()["power"]["is"]), (1, "off"))      # refused again: six hours more
        waits = self.submit(needs=dict(cores=1, gb=1), on=name)
        self.assertIn("until its cloud account is paid again", self.store.job(waits)["reason"]["text"])
        self.store.cancel(waits)
        self.cloud.start = mock.Mock(side_effect=No("unavailable", "a fault"))
        self.now += 5 * 3600
        self.go(60)
        self.assertTrue(self.cloud.start.called and self.store._one("SELECT 1 FROM unpaid"))     # says nothing of the bill
        self.cloud.start = start
        self.now += 3600
        self.go(100)
        self.assertEqual((self.machine()["power"]["is"], self.store._one("SELECT 1 FROM unpaid")), ("on", None))

    def test_one_refusal_for_lack_of_payment_goes_for_all_of_the_bill(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        self.go(5, leaving=dict(change=self.wait(name)["leave"]["change"], ok=True, kept_until=None))
        self.go(60)
        for other in ("second", "third"):
            self.store._run("INSERT INTO machines(name,config,facts,power,heard,workspaces) SELECT ?,json_set(config,'$.name',?,'$.cloud.name',?),facts,power,heard,"
                            "'[]' FROM machines WHERE name=?", other, other, other, name)
            self.cloud.machines[other] = dataclasses.replace(self.cloud.machines[name], name=other)
        start, self.cloud.start = self.cloud.start, mock.Mock(side_effect=No("unpaid", "no billing"))
        self.cloud.create = mock.Mock(side_effect=No("unpaid", "no billing"))
        waits = self.submit(needs=dict(cores=1, gb=1), on=None)
        self.go(600)
        self.assertEqual((self.cloud.start.call_count + self.cloud.create.call_count), 1)
        self.assertIn("paid again", self.store.job(waits)["reason"]["text"])
        self.now += 3600
        self.go(60)
        self.assertEqual((self.cloud.start.call_count + self.cloud.create.call_count), 2)      # one, to see
        self.store._run("UPDATE unpaid SET at=?", self.now + 9e5)       # a person knows that it takes longer
        self.now += 7200
        self.go(60)
        self.assertEqual((self.cloud.start.call_count + self.cloud.create.call_count), 2)
        self.store._run("DELETE FROM unpaid")
        self.cloud.start = start
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now - 3600)
        self.go(100)
        self.assertEqual(self.states(waits), ["granted"])
        self.assertEqual([r["power"]["error"] for r in self.store._run("SELECT power FROM machines WHERE json_extract(power,'$.is')='off'") if
                          r["power"].get("error", "").startswith("unpaid")], [])

    def test_with_none_to_try_one_goes_in_six_hours(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now - 6 * 3600)
        with self.store._tx():
            m = self.store._machine(name)
            self.assertEqual([self.store._pays(m), self.store._pays(m)], [True, False])
            self.now += 6 * 3600 + 1
            self.assertTrue(self.store._pays(m))

    def test_a_hold_a_person_set_ahead_outlasts_what_the_cloud_answers(self):
        name, g = self.brought_up()
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now + 9e5)
        self.go(10, ended(g))
        self.go(1200)
        self.assertEqual((self.machine()["power"]["is"], self.store._one("SELECT at>? later FROM unpaid", self.now)["later"]), ("on", 1))

    def test_an_account_with_a_bill_of_its_own_is_not_held_with_the_clouds_others(self):
        self.manage(vars=dict(billing="other"))
        self.store._run("INSERT INTO unpaid VALUES('p',?)", self.now + 9e5)
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        self.go(5, leaving=dict(change=self.wait(name)["leave"]["change"], ok=True, kept_until=None))
        self.go(60)
        self.assertEqual(self.machine()["power"]["is"], "off")
        self.cloud.start = mock.Mock(side_effect=No("unpaid", "no billing"))
        self.submit(needs=dict(cores=1, gb=1), on=name)
        self.go(30)
        self.assertEqual([r["cloud"] for r in self.store._run("SELECT cloud FROM unpaid ORDER BY cloud")], ["p", "p/other"])

    def test_somebody_connected_or_work_from_outside_keeps_it(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        load = dict(open=True, why="", busy_cores=0, pool_cores=0, free_gb=12, disk_free_gb=80, gpus=[], people=1)
        self.go(1200, now=load)
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.go(1200, now=load | dict(people=0, busy_cores=3))
        self.go(1200, now=load | dict(people=0, open=False, ruled=True))       # a landing's gate, between two of its steps
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.go(700, now=load | dict(people=0))
        self.assertEqual(self.machine()["power"]["is"], "leaving")
        leave = self.wait(name)["leave"]
        self.go(5, leaving=dict(change=leave["change"], ok=False, why="somebody is connected"))
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.assertNotIn("leave", self.wait(name))

    def test_work_that_comes_while_it_is_asked_to_go_keeps_it(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        self.assertEqual(self.machine()["power"]["is"], "leaving")
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(10)
        self.assertEqual((self.states(job), len(self.cloud.machines)), (["granted"], 1))
        self.assertNotIn("leave", self.wait(name))

    def test_a_spot_machine_taken_away_gives_its_job_to_another(self):
        name, g = self.brought_up()
        self.go(30, attempt(g))
        self.cloud.machines[name].power = "off"
        self.go(40)
        self.assertEqual(self.store.job(g["job"])["state"], "running")      # not heard is no loss
        self.go(40)
        job = self.store.job(g["job"])
        self.assertEqual((job["rerun_of_unknown_end"], job["state"]), (True, "queued"))
        self.assertEqual(self.machine()["power"]["is"], "starting")
        # It had finished just before: what its disk says is the job's end, and nothing runs again.
        self.go(70, ended(g), incarnation="boot2/store")
        job = self.store.job(g["job"])
        self.assertEqual((job["state"], job["attempt"], job["end"]["exit"]), ("finished", 1, 0))

    def test_once_and_a_continuation_are_not_run_again(self):
        name, g = self.brought_up()
        ws = dict(id="w1", project="test", worktree="work", commit=self.sha, job=g["job"], attempt=1, busy=False)
        self.go(5, ended(g, workspace=dict(id="w1", fresh=True, **{"from": None})), workspaces=[ws])
        again = self.submit(**{"in": g["job"]}, needs=dict(cores=1, gb=1), on=None)
        [h] = self.wait(name)["grants"]
        self.assertEqual(h["job"], again)
        self.go(5, attempt(h), workspaces=[ws])
        self.cloud.machines[name].power = "off"
        self.go(80, up=False)
        self.assertEqual(self.states(again), ["lost"])

    def test_one_that_never_reports_is_deleted_and_counts_against_its_kind(self):
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(100, up=False)
        name = self.machine()["name"]
        self.store.trouble(name, "apt: no such package")
        self.go(830, up=False)
        self.assertIn(("delete", name), self.cloud.asked)
        self.assertIn("no such package", self.store.top()["kinds"][0]["error"])
        self.assertEqual(self.states(job), ["queued"])

    def test_a_cloud_that_bills_by_the_hour_keeps_what_is_paid_and_deletes(self):
        self.cloud.STOPS, self.cloud.BILLED_HOURLY = False, True
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(2400)
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.go(900)
        self.assertEqual(self.wait(name)["leave"]["how"], "delete")

    def off_with_consent(self, kept_until=None):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.go(5, leaving=dict(change=leave["change"], ok=True, kept_until=kept_until))
        self.go(40)
        self.assertEqual(self.machine()["power"]["is"], "off")
        return name, g

    def test_a_machine_taken_back_is_known_to_be_off_soon(self):
        """Google says "stopping" for a minute. The next look came five minutes later, with GPU jobs waiting for the machine."""
        name, g = self.brought_up()
        self.go(30, dict(job=g["job"], attempt=1, state="running"))
        self.cloud.machines[name].power = "stopping"
        self.go(80, up=False)
        self.assertEqual(self.machine()["power"]["is"], "on")
        self.cloud.machines[name].power = "off"
        self.go(45, up=False)
        self.assertNotEqual(self.machine()["power"]["is"], "on")

    def test_one_that_was_silent_for_long_and_is_back_is_known_to_be_off_soon_too(self):
        name, g = self.brought_up()
        for silent in (900, 30):
            self.go(30, dict(job=g["job"], attempt=1, state="running"))
            self.go(silent, up=False)
            self.assertEqual(self.machine()["power"]["is"], "on")
        self.cloud.machines[name].power = "off"
        self.go(60, up=False)
        self.assertNotEqual(self.machine()["power"]["is"], "on")

    def test_a_machine_whose_zone_is_full_is_asked_for_every_minute(self):
        """One came up at the tenth request, seven minutes after it was taken back; by pauses that double it is half an hour."""
        name, _ = self.off_with_consent()
        self.submit(on=name)
        start, self.cloud.start = self.cloud.start, mock.Mock(side_effect=No("unavailable", "no room in here"))
        self.go(600)
        self.assertGreaterEqual(self.cloud.start.call_count, 8)
        self.cloud.start = start
        self.go(75)
        self.assertIn(self.machine()["power"]["is"], ("starting", "on"))

    def test_a_disk_nobody_has_answered_for_is_started_and_not_deleted(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.cloud.machines[name].power = "off"         # taken away, or switched off by itself: no yes of its runner
        self.go(80, up=False)
        with self.assertRaisesRegex(wire.WireError, "without handing over"):
            self.store.by_hand("down", name, dict(how="delete"))
        self.go(7300, up=False)
        self.assertIn(("start", name), self.cloud.asked)
        self.assertNotIn(("delete", name), self.cloud.asked)
        self.cloud.machines[name].power = "off"         # again: the unused day doesn't begin anew
        self.go(120, up=False)
        self.assertEqual(self.cloud.asked.count(("start", name)), 2)

    def test_outputs_in_their_days_keep_a_disk_also_from_a_person(self):
        name, _ = self.off_with_consent(self.now + 100_000)
        with self.assertRaisesRegex(wire.WireError, "in their days"):
            self.store.by_hand("down", name, dict(how="delete"))
        self.store.by_hand("down", name, dict(how="delete", force=True))
        self.go(40)
        self.assertEqual(self.cloud.machines, {})

    def test_one_that_somebody_started_is_not_deleted_on_an_old_yes(self):
        name, _ = self.off_with_consent()
        self.store.by_hand("down", name, dict(how="delete"))
        self.cloud.machines[name].power = "on"
        self.go(20, up=False)
        self.assertEqual((self.machine()["power"]["is"], list(self.cloud.machines)), ("on", [name]))

    def test_a_start_that_reports_after_all_is_not_stopped(self):
        name, _ = self.off_with_consent()
        self.store.by_hand("up", name, {})
        while self.machine()["power"]["is"] != "leaving":       # given up: a stop is due
            self.go(5, up=False)
        self.report(machine=name, facts=UP, incarnation="boot2/store")
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(30, incarnation="boot2/store")
        self.assertEqual((self.states(job), self.cloud.machines[name].power), (["granted"], "on"))

    def test_a_leave_that_was_taken_back(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.store.machine(dict(permissions=dict(start=True, stop=False, delete=False)), name)
        self.go(30, leaving=dict(change=leave["change"], ok=True))
        self.assertEqual((self.machine()["power"]["is"], self.cloud.machines[name].power), ("on", "on"))

    def test_a_hand_added_machine_with_a_cloud(self):
        self.cloud.machines["theirs"] = Seen("theirs", "here", "on", {}, 5, 5, False, "t", None)
        token = self.store.machine(dict(name="mine", projects="all", cloud=dict(account="a", place="here", name="theirs"),
                                        permissions=dict(start=True, stop=True, delete=False)))["token"]
        self.go(20, up=False)                            # its runner has not come yet
        self.assertTrue(token)
        for _ in range(200):
            self.now += 5
            self.report(machine="mine", facts=UP)
            self.clouds.step("a")
            self.store.shape()
        mine = next(m for m in self.store.machines() if m["name"] == "mine")
        self.assertEqual((mine["power"]["price"]["on"], mine["power"]["is"], self.wait("mine")["leave"]["how"]), (1.5, "leaving", "stop"))
        with self.assertRaisesRegex(wire.WireError, "nobody to switch them off"):
            self.clouds.set(dict(ssh_keys=[], tailnet="", accounts=[], kinds=[]))

    def test_a_card_in_use_from_outside(self):
        name, g = self.brought_up()
        facts = UP | dict(gpus=[dict(index=0, gb=24, name="")])
        load = dict(open=True, why="", busy_cores=0, pool_cores=0, free_gb=12, disk_free_gb=80, people=0,
                    gpus=[dict(index=0, use=.9, used_gb=18, pool_gb=0)])
        self.go(10, ended(g), facts=facts, now=load)
        self.go(900, facts=facts, now=load)
        self.assertEqual(self.machine()["power"]["is"], "on")

    def test_a_job_cancelled_while_a_machine_was_being_thought_of(self):
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        planned = self.store.planned
        self.store.cancel(job)
        self.store.planned = planned
        self.store.shape()
        self.assertEqual([m["name"] for m in self.store.machines()], ["one"])

    def test_the_log_of_a_job_that_ran_twice_is_one(self):
        name, g = self.brought_up()
        self.go(5, attempt(g))
        self.store.append(name, g["job"], 1, 0, b"first\n")
        self.cloud.machines[name].power = "off"
        self.go(70, up=False)
        self.assertEqual(self.store.log(g["job"], 0)[1], b"first\n")          # its real end may still come: said once it does run again
        self.store.append(name, g["job"], 1, 6, b"late\n")
        self.go(80, incarnation="boot2/store")
        [h] = self.wait(name, "boot2/store")["grants"]
        self.store.append(name, g["job"], 1, 11, b"too late\n")
        whole = self.store.log(g["job"], 0)[1]
        self.assertRegex(whole, rb"^first\nlate\n\n\[devcloud: .* went down; the job runs again\]\n$")
        self.report(attempt(h), machine=name, facts=UP, incarnation="boot2/store")
        self.store.append(name, h["job"], 2, 0, b"second\n")
        for start in range(len(whole) + 8):
            _, data, after, total = self.store.log(g["job"], start)
            self.assertEqual((data, after, total), ((whole + b"second\n")[start:], len(whole) + 7, len(whole) + 7))
        self.report(ended(h, log_bytes=12), machine=name, facts=UP, incarnation="boot2/store")
        self.assertEqual(self.store.log(g["job"], 0)[2:], (len(whole) + 7, len(whole) + 12))     # five are still to come
        (self.store.logs / f"{g['job']}-1").unlink()                          # as after a restore
        _, data, after, _ = self.store.log(g["job"], 0)
        self.assertRegex(data, rb"^\n\[devcloud: 11 bytes of the log are not here\]\n\n\[devcloud: .* went down; the job runs again\]\nsecond\n$")
        self.assertEqual((after, self.store.log(g["job"], len(whole))[1]), (len(whole) + 7, b"second\n"))       # no place moved

    def test_a_job_that_outgrew_what_was_kept_for_it_runs_again_with_all_of_it(self):
        with self.store._tx():
            for i in range(3):
                self.store._run("INSERT INTO use_history(job,project,name,seconds,machine,cores,gb,gpu,gpu_gb,exit) VALUES(?,'test','hog',60,'x',1,2,0,0,0)", 9000 + i)
        job = self.submit(name="hog", needs=dict(cores=1, gb=8), on=None)
        with mock.patch.dict(UP, reserves=True):
            self.go(80)
            beside = self.submit(name="hog", needs=dict(cores=1, gb=8), on=None)        # 16 GB of limits where jobs have 14
            self.assertEqual(self.states(beside), ["granted"])
            self.store.cancel(beside)
            g = next(g for g in self.wait(self.machine()["name"])["grants"] if g["job"] == job)
            self.assertEqual((g["reserve_gb"], g["submission"]["needs"]["gb"]), (2.75, 8))
            self.go(5, attempt(g))
            self.go(5, ended(g, why="room"))
            again = next(g for g in self.wait(self.machine()["name"])["grants"] if g["job"] == job)
            self.go(5, attempt(again), ended(again, why="machine-memory"))          # somebody else's doing: once more
            third = next(g for g in self.wait(self.machine()["name"])["grants"] if g["job"] == job)
        self.assertEqual((again["job"], again["attempt"], again["reserve_gb"]), (job, 2, 8))
        self.assertEqual((third["attempt"], third["reserve_gb"]), (3, 8))

    def test_a_machine_that_comes_back_and_ends_its_job_as_interrupted_counts_once(self):
        name, g = self.brought_up()
        self.go(5, attempt(g))
        with self.store._tx():
            self.store._run("UPDATE jobs SET reruns=2")
        self.cloud.machines[name].power = "off"
        self.go(70, up=False)
        self.store.machine(dict(state="draining"), name)
        for said in (attempt(g), ended(g, why="interrupted")):
            self.report(said, machine=name, facts=UP, incarnation="boot2/store")
        row = self.store._row(g["job"])
        self.assertEqual((row["state"], row["reruns"], len(row["before"])), ("queued", 3, 1))

    def test_a_kind_that_is_spot_only(self):
        self.manage(spot="only")
        self.cloud.no = {("here", True), ("there", True)}
        self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(30)
        self.assertEqual(self.cloud.asked, [("create", "here", True), ("create", "there", True)])
        self.assertIn("no room", self.store.top()["kinds"][0]["error"])

    def test_a_yes_does_not_outlive_the_work_that_came_after_it(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.report(machine=name, facts=UP, leaving=dict(change=leave["change"], ok=True))
        job = self.submit(needs=dict(cores=8, gb=8), on=None)       # before the cloud was asked
        self.store.shape()
        self.go(10)
        self.assertEqual(self.states(job), ["granted"])
        self.cloud.machines[name].power = "off"
        self.go(60, up=False)
        self.assertIn(self.machine()["power"]["is"], ("off", "starting"))
        self.assertIsNone(self.machine()["power"]["consent"])

    def test_a_kind_that_comes_up_without_its_card_is_not_made_again_and_again(self):
        self.manage(gpus=[dict(name="L4", gb=24)], most=None)
        self.submit(needs=dict(cores=1, gb=1, gpu=True, gpu_gb=8), on=None)
        self.go(900)
        self.assertLessEqual(len([a for a in self.cloud.asked if a[0] == "create"]), 3)
        self.assertIn("without its GPU", self.store.top()["kinds"][0]["error"])

    def test_what_can_not_be_switched_off_again_is_not_started_for_its_disk(self):
        for state, may in (("open", dict(start=True, stop=False, delete=True)), ("out", dict(start=True, stop=True, delete=True))):
            with self.subTest(state):
                self.cloud.asked.clear()
                self.cloud.machines["theirs-" + state] = Seen("theirs-" + state, "here", "off", {}, 5, 5, False, "t", None)
                self.store.machine(dict(name="mine-" + state, state=state, projects="all", permissions=may,
                                        cloud=dict(account="a", place="here", name="theirs-" + state)))
                self.go(40, up=False)
                self.now += 90_000
                self.go(40, up=False)
                self.assertEqual(self.cloud.asked, [])

    def test_by_hand(self):
        m = self.store.by_hand("kind", "big", dict(by="me"))
        self.assertEqual(m["power"]["is"], "starting")
        self.go(80)
        with self.assertRaisesRegex(wire.WireError, "is on"):
            self.store.by_hand("up", m["name"], {})
        self.store.by_hand("down", m["name"], dict(how="delete"))
        leave = self.wait(m["name"])["leave"]
        self.go(5, leaving=dict(change=leave["change"], ok=True))
        self.go(40)
        self.assertEqual(self.cloud.machines, {})
        with self.assertRaisesRegex(wire.WireError, "knows no cloud account"):
            self.store.by_hand("down", "one", {})

    def test_cost_lines(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.go(5, leaving=dict(change=leave["change"], ok=True, kept_until=None))
        self.go(60)
        lines = [tuple(r) for r in self.store.db.execute('SELECT "is", price, until-since FROM power_spans')]
        self.assertEqual([(what, price["on"], price["off"]) for what, price, _ in lines], [("on", .5, .05), ("off", .5, .05)])
        self.assertGreater(lines[0][2], 700)


class Restored(Fleet):
    def restore(self, copy, name="restored"):
        profile = (self.root / "state/clouds.json").read_text()
        self.open(name, copy)
        (self.root / name / "clouds.json").write_text(profile)
        self.clouds = Clouds(self.store, lambda *a: self.cloud, lambda secret: "k", clock=lambda: self.now)

    def test_a_machine_made_after_the_copy_is_known_by_its_label_and_token(self):
        copy = self.store.backup()
        name, g = self.brought_up()
        token = self.store.runner_token(name)
        self.now += 10
        self.restore(copy)
        self.assertTrue(self.store.top()["recover"])
        self.clouds.step("a")
        self.assertEqual(self.store.top()["recover"], {"waiting_for": [name]})
        self.assertEqual(self.store.authenticate(token, "runner"), name)
        self.report(attempt(g), machine=name, facts=UP)
        self.assertEqual((self.store.top()["recover"], self.states(g["job"])), (None, ["running"]))

    def test_a_start_of_the_copy_is_not_given_up_before_its_machine_has_reported(self):
        job = self.submit(needs=dict(cores=8, gb=8), on=None)
        self.go(20)
        copy = self.store.backup()
        self.go(60)
        name = self.machine()["name"]
        [g] = self.wait(name)["grants"]
        self.now += 2000
        self.restore(copy)
        for _ in range(5):
            self.now += 20
            self.clouds.step("a")
            self.store.shape()
        self.assertEqual((list(self.cloud.machines), self.store.top()["recover"]), ([name], {"waiting_for": [name]}))
        self.report(attempt(g), machine=name, facts=UP)
        self.assertEqual(self.states(job), ["running"])

    def test_a_create_that_went_on_to_another_place(self):
        self.submit(needs=dict(cores=8, gb=8), on=None)
        self.cloud.no = {("here", True)}
        self.store.shape()
        copy = self.store.backup()
        self.go(20)
        self.restore(copy)
        self.clouds.step("a")
        self.assertEqual(self.machine()["cloud"]["place"], "there")

    def test_a_create_that_went_on_and_reported_before_the_list_came(self):
        self.submit(needs=dict(cores=8, gb=8), on=None)
        self.cloud.no = {("here", True)}
        self.store.shape()
        copy = self.store.backup()
        self.go(20)
        self.now += 60
        self.restore(copy)
        self.report(machine=self.machine()["name"], facts=UP)
        self.clouds.step("a")
        self.assertEqual((self.machine()["cloud"]["place"], self.store.top()["recover"]), ("there", None))

    def test_one_wrong_list_after_a_restore_ends_no_job(self):
        name, g = self.brought_up()
        self.go(10, attempt(g))
        self.restore(self.store.backup())
        there = self.cloud.machines.pop(name)
        self.clouds.step("a")
        self.now += 20
        self.clouds.step("a")
        self.cloud.machines[name] = there
        for _ in range(4):
            self.now += 20
            self.clouds.step("a")
        self.assertEqual(self.store.top()["recover"], {"waiting_for": [name]})
        self.report(attempt(g), machine=name, facts=UP)
        self.assertEqual(self.states(g["job"]), ["running"])

    def test_a_start_the_cloud_never_heard_of_does_not_hold_up_recovery(self):
        self.cloud.machines["theirs"] = Seen("theirs", "here", "off", {}, 5, 5, False, "t", None)
        self.store.machine(dict(name="mine", projects="all", cloud=dict(account="a", place="here", name="theirs"),
                                permissions=dict(start=True, stop=True, delete=False)))
        self.go(40, up=False)
        self.store.by_hand("up", "mine", {})
        self.restore(self.store.backup())
        for _ in range(5):
            self.now += 20
            self.clouds.step("a")
        self.assertIsNone(self.store.top()["recover"])
        self.assertEqual(self.machine()["power"]["is"], "off")

    def test_a_stopped_machine_added_by_hand_does_not_hold_up_recovery(self):
        self.cloud.machines["theirs"] = Seen("theirs", "here", "off", {}, 5, 5, False, "t", None)
        self.store.machine(dict(name="mine", projects="all", cloud=dict(account="a", place="here", name="theirs")))
        self.go(40, up=False)
        self.restore(self.store.backup())
        for _ in range(5):
            self.now += 20
            self.clouds.step("a")
        self.assertIsNone(self.store.top()["recover"])

    def test_a_refusal_of_a_grant_the_record_never_made_is_acknowledged(self):
        answer = self.report(dict(job=77, attempt=1, state="refused", why="stopped", log_bytes=0), machine="one")
        self.assertEqual(answer["acked"], [[77, 1]])

    def test_nothing_is_stopped_on_a_yes_from_before_the_copy(self):
        name, g = self.brought_up()
        self.go(10, ended(g))
        self.go(620)
        leave = self.wait(name)["leave"]
        self.report(machine=name, facts=UP, leaving=dict(change=leave["change"], ok=True))
        copy = self.store.backup()
        self.restore(copy)
        self.clouds.step("a")
        self.report(machine=name, facts=UP)
        self.clouds.step("a")
        self.assertEqual((self.machine()["power"]["is"], [a for a in self.cloud.asked if a[0] != "create"]), ("on", []))

    def test_a_record_of_the_first_release_opens(self):
        old = self.root / "old"
        old.mkdir()
        with sqlite3.connect(old / "record.sqlite") as db:
            db.execute("CREATE TABLE machines(name TEXT PRIMARY KEY, config JSON, incarnation TEXT, seq INTEGER, heard REAL, facts JSON, load JSON, "
                       "workspaces JSON, waiting INTEGER DEFAULT 0)")
            db.execute("CREATE TABLE jobs(id INTEGER PRIMARY KEY, key TEXT UNIQUE, submission JSON, submitted REAL, state TEXT, attempt INTEGER DEFAULT 0,"
                       "cancelled INTEGER DEFAULT 0, ended REAL, why TEXT DEFAULT '', reason JSON, estimate JSON, missing INTEGER DEFAULT 0, "
                       "priority INTEGER DEFAULT 0)")
            db.execute("INSERT INTO machines(name,config) VALUES('m',?)", (json.dumps(dict(
                name="m", state="open", projects="all", permissions={}, ssh=None, owner=None, kind=None)),))
        store = Store(old, clock=lambda: self.now)
        self.addCleanup(store.close)
        self.assertEqual([m["name"] for m in store.top()["machines"]], ["m"])


class Outputs(Fleet):
    def setUp(self):
        super().setUp()
        self.server = Server(("127.0.0.1", 0), self.store, self.clouds)
        self.store.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=.01), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, token="", **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, body, {"Authorization": f"Bearer {token}", "X-Devcloud-Wire": "1", **headers})
        answer = c.getresponse()
        return answer.status, answer.headers, answer.read()

    def sent(self):
        name, g = self.brought_up()
        end = ended(g, outputs=["build/a b", "tree"])
        self.go(10, end)
        token = self.store.runner_token(name)
        put = f"/v1/runner/output?job={g['job']}&attempt=1&path={{}}&mode=755&tar={{}}&until={self.now + 9000}"
        self.assertEqual(self.ask("POST", put.format("build/a%20b", 0), b"x" * 3_000_000, token)[0], 200)
        return name, g, token, end

    def off(self, name, end):
        self.cloud.machines[name].power = "off"
        self.go(80, end)
        self.assertEqual(self.machine()["power"]["is"], "off")

    def test_an_output_of_a_machine_that_is_off_comes_from_the_coordinator(self):
        name, g, token, end = self.sent()
        self.assertTrue(self.store.ticket(g["job"], "build/a b")["url"].startswith("http://10.0.0.9"))
        self.off(name, end)
        ticket = self.store.ticket(g["job"], "build/a b")
        parts = urllib.parse.urlsplit(ticket["url"])
        status, headers, data = self.ask("GET", parts.path, **{"X-Ticket": ticket["ticket"]})
        self.assertEqual((status, headers["X-Mode"], len(data)), (200, "755", 3_000_000))
        if shutil.which("zstd"):
            self.assertLess(self.store.kept_path(g["job"], 1, "build/a b", shutil.which("zstd")).stat().st_size, 3000)
            status, headers, data = self.ask("GET", parts.path, **{"X-Ticket": ticket["ticket"], "Accept-Encoding": "zstd"})
            self.assertEqual((headers["Content-Encoding"], int(headers["Content-Length"])), ("zstd", len(data)))
            self.assertEqual(subprocess.run(["zstd", "-dqc"], input=data, capture_output=True).stdout, b"x" * 3_000_000)
        self.assertEqual(self.ask("GET", parts.path, **{"X-Ticket": "1.2"})[0], 403)
        self.assertEqual(self.ask("GET", parts.path.replace("a%20b", "..%2F..%2Frecord.sqlite"), **{"X-Ticket": ticket["ticket"]})[0], 403)
        # a consumer takes it from there too, so it waits for no machine but its own
        self.store.kept_path(g["job"], 1, "build/a b", shutil.which("zstd")).rename(self.root / "aside")       # as after a restore
        self.assertEqual(self.store.ticket(g["job"], "build/a b"), "starting")
        (self.root / "aside").rename(self.store.kept_path(g["job"], 1, "build/a b", shutil.which("zstd")))
        later = self.submit(after=[dict(job=g["job"], path="build/a b")], needs=dict(cores=1, gb=1), on=None)
        self.assertNotEqual(self.store.job(later)["reason"]["kind"], "input")

    def test_an_output_that_its_machine_sent_away_for_room_comes_from_the_coordinator(self):
        name, g, token, end = self.sent()
        end |= dict(outputs=["tree"], not_kept={"build/a b": "kept until then", "none": "there was no such path"})
        self.go(10, end)
        self.assertEqual(self.store.job(g["job"])["outputs"], ["tree", "build/a b"])
        self.assertIn("/out/", self.store.ticket(g["job"], "build/a b")["url"])
        self.assertFalse(self.store.ticket(g["job"], "build/a b")["url"].startswith("http://10.0.0.9"))

    def test_a_disk_that_fills_lets_go_of_what_nobody_wants(self):
        name, g, token, end = self.sent()
        end |= dict(outputs=["tree"], not_kept={"build/a b": "kept until then"})
        self.go(10, end)
        put = f"/v1/runner/output?job={g['job']}&attempt=1&path=tree&mode=755&tar=0&until={self.now + 9e5}"
        self.assertEqual(self.ask("POST", put, b"x", token)[0], 200)
        with self.store._tx():
            self.store._run("UPDATE kept SET until=?", self.now + 9e5)
            self.store._run("INSERT INTO keeps VALUES(?,?,?)", g["job"], "tree", self.now + 14 * 3600)
        self.assertEqual(self.store.evicted(1), [])             # too young
        self.now += 13 * 3600
        self.assertEqual((self.store.expired(), self.store.evicted(0)), ([], []))
        needs = self.submit(after=[dict(job=g["job"], path="build/a b")], needs=dict(cores=1, gb=1), on=None)
        with self.store._tx():
            self.store._run("DELETE FROM keeps WHERE path!='tree'")
        self.now += 13 * 3600
        with self.store._tx():
            self.store._run("DELETE FROM keeps WHERE path!='tree'")
            self.store._run("UPDATE keeps SET until=?", self.now + 3600)
        self.assertEqual(self.store.evicted(1 << 40), [])       # one is a job's that may run again, somebody asked for the other
        self.store.cancel(needs)
        self.assertEqual(self.store.evicted(1 << 40), [(g["job"], "build/a b")])
        self.now += 2 * 3600
        self.assertEqual(self.store.evicted(1 << 40), [(g["job"], "tree")])
        self.assertEqual((len(list(self.store.gone.iterdir())), any((self.store.kept / f"{g['job']}-1").iterdir())), (2, False))

    def test_of_a_full_disk_the_large_outputs_go_first_and_none_that_a_job_named_lately(self):
        name, g, token, end = self.sent()
        promise = "kept until 2999-01-01 00:00 UTC"
        end |= dict(outputs=[], not_kept={"build/a b": promise, "tree": promise})
        self.go(10, end)
        put = f"/v1/runner/output?job={g['job']}&attempt=1&path=tree&mode=755&tar=0&until={self.now + 9e5}"
        self.assertEqual(self.ask("POST", put, os.urandom(4 << 20), token)[0], 200)
        with self.store._tx():
            self.store._run("UPDATE kept SET until=?", self.now + 9e5)
        self.now += 11 * 3600
        again = dict(after=[dict(job=g["job"], path="build/a b")], needs=dict(cores=1, gb=1), on=None)
        used = self.submit(**again)
        with self.store._tx():
            self.store._run("UPDATE jobs SET state='finished' WHERE id=?", used)
            self.store._run("DELETE FROM keeps")
        self.now += 2 * 3600
        self.assertEqual(self.store.evicted(1), [])
        self.now += 11 * 3600
        self.assertEqual(self.store.evicted(1), [(g["job"], "tree")])
        with self.assertRaisesRegex(wire.WireError, "2999.* not there any more"):
            self.store.ticket(g["job"], "tree")

    def test_a_deletion_does_not_wait_for_the_job_that_wants_an_output(self):
        name, g, token, end = self.sent()
        self.store.machine(dict(state="draining"), name)
        waits = dict(needs=dict(cores=1, gb=1), on=None)            # for a machine that is about to be made
        self.submit(after=[dict(job=g["job"], path="build/a b")], **waits)
        later = self.submit(after=[dict(job=g["job"], path="tree")], **waits)
        self.go(10, end)
        with self.assertRaisesRegex(wire.WireError, "output that is waited for"):
            self.store.by_hand("down", name, dict(how="stop"))
        self.store.by_hand("down", name, dict(how="delete"))
        leave = self.wait(name)["leave"]
        self.go(5, end, leaving=dict(change=leave["change"], ok=True, kept_until=None))
        self.go(5, end)
        self.assertNotIn(("delete", name), self.cloud.asked)            # it said yes without having sent all of them
        self.assertEqual(next(m for m in self.store.machines() if m["name"] == name)["power"]["is"], "on")
        put = f"/v1/runner/output?job={g['job']}&attempt=1&path=tree&mode=755&tar=0&until={self.now + 9000}"
        self.assertEqual(self.ask("POST", put, b"x", token)[0], 200)
        self.store.by_hand("down", name, dict(how="delete"))
        leave = self.wait(name)["leave"]
        self.go(5, end, leaving=dict(change=leave["change"], ok=True, kept_until=None))
        self.go(5, end)
        self.assertIn(("delete", name), self.cloud.asked)
        self.assertNotEqual(self.store.job(later)["reason"]["kind"], "input")

    def test_one_that_only_the_stopped_machine_has_starts_it(self):
        name, g, token, end = self.sent()
        self.off(name, end)
        self.submit(after=[dict(job=g["job"], path="tree")], needs=dict(cores=1, gb=1), on=None, background=True)
        self.assertEqual(self.machine()["power"]["is"], "starting")
        self.go(80, end, incarnation="boot2/store")
        self.assertEqual(self.store.ticket(g["job"], "tree")["machine"], name)

    def test_a_disk_stays_while_a_job_waits_for_what_is_on_it(self):
        name, g = self.brought_up()
        end = ended(g, outputs=["tree"])
        self.go(10, end)
        self.go(620, end)
        leave = self.wait(name)["leave"]
        self.go(5, end, leaving=dict(change=leave["change"], ok=True, kept_until=self.now + 100))
        self.go(40, end)
        self.assertEqual(self.machine()["power"]["is"], "off")
        with self.store._tx():          # as after starts that failed
            self.store._power(self.store._machine(name), paused=self.now + 300)
        job = self.submit(after=[dict(job=g["job"], path="tree")], needs=dict(cores=1, gb=1), on=None)
        self.now += 200
        with self.assertRaisesRegex(wire.WireError, f"job {job} waits for an output"):
            self.store.by_hand("down", name, dict(how="delete"))
        self.go(7300, end, incarnation="boot2/store")               # it is tried again, and the job gets it
        self.assertNotIn(("delete", name), self.cloud.asked)
        self.assertEqual(self.states(job), ["granted"])

    @mock.patch("pool.coord.plan.ASIDE_S", 0)
    @mock.patch("pool.coord.grow.ASIDE_S", 0)
    def test_background_work_goes_on_from_one_kind_to_another(self):
        self.clouds.set(dict(ssh_keys=[], tailnet="s", accounts=[dict(name="a", provider="p", secret="hidden")],
                             kinds=[KIND, KIND | dict(name="card", gpus=[dict(name="L4", gb=24)])]))
        job = self.submit(needs=dict(cores=8, gb=8), on=None, background=True)
        self.go(80)
        [g] = self.wait(self.machine()["name"])["grants"]
        self.submit(after=[dict(job=job, path="tree")], needs=dict(cores=1, gb=1, gpu=True, gpu_gb=8), on=None, background=True)
        self.go(20)
        self.assertEqual(len(self.cloud.machines), 1)
        self.go(20, ended(g, outputs=["tree"]))
        self.assertEqual(sorted(m["name"].split("-")[1] for m in self.store.machines() if m["state"] != "gone"), ["big", "card"])

    def test_machines_left_by_a_profile_without_kinds_still_join(self):
        self.clouds.set(dict(ssh_keys=[], tailnet="", accounts=[dict(name="a", provider="p", secret="hidden")], kinds=[]))
        self.assertEqual(self.clouds.profile["tailnet"], "s")

    def test_what_the_profile_holds_back(self):
        client = self.store.token("client", "mac")
        status, _, data = self.ask("GET", "/v1/top", token=client)
        self.assertEqual((status, b"hidden" in data), (200, False))
        self.assertNotIn(b"hidden", self.store.backup())
        self.assertEqual((self.root / "state/clouds.json").stat().st_mode & 0o777, 0o600)

    def test_a_new_machine_gets_its_program(self):
        name, *_ = self.sent()
        status, _, data = self.ask("GET", "/v1/runner/app", token=self.store.runner_token(name))
        self.assertEqual((status, data[:2]), (200, b"\x1f\x8b"))


class Boot(unittest.TestCase):
    def test_the_script_is_a_shell_script_that_keeps_its_secrets_out_of_its_log(self):
        import subprocess
        text = boot.script("dcp-big-7", "http://c:1", "TOKEN'x", ["ssh-ed25519 K"], dict(setup="#!/bin/sh\necho hi\n"), "tskey-1")
        self.assertEqual(subprocess.run(["bash", "-n"], input=text, text=True, capture_output=True).stderr, "")
        loud = False
        for line in text.splitlines():
            loud = {"set -x": True, "set +x": False, "set -xeuo pipefail": True, "  set +x": loud}.get(line, loud)
            self.assertFalse(loud and ("TOKEN" in line or "tskey-1" in line), line)


if __name__ == "__main__":
    unittest.main()
