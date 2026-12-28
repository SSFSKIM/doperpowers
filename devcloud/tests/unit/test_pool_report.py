"""What the pool cost and wasted: small records whose answers are worked out by hand."""

import itertools
import json
import pathlib
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import _path  # noqa: F401
from pool.client import cli
from pool.client import report as told
from pool.coord.fleet import encode
from pool.coord.report import report
from pool.coord.store import Store

T0 = 1_800_000_000      # the start of an hour
H, M = 3600, 60
USD = dict(on=2.0, off=.1, currency="USD", stops=True, hourly=False)


class Record(unittest.TestCase):
    """A record whose rows are what the coordinator writes, with times in seconds after T0. Machines have 16 cores, 64 GB of which 4 are kept."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = T0 + 24 * H
        self.store = Store(pathlib.Path(folder.name), clock=lambda: self.at)
        self.addCleanup(self.store.close)
        self.ids = itertools.count(1)

    def put(self, table, **row):
        self.store.db.execute(f"INSERT INTO {table}({','.join(chr(34) + k + chr(34) for k in row)}) VALUES({','.join('?' * len(row))})",
                              [encode(v) if isinstance(v, (dict, list)) else v for v in row.values()])

    def machine(self, name, on=(), power="on", kind=None, cloud=True, projects="all", gpus=(), made=None, leaves=True, may=True, **load):
        """`on`: the hours of samples; those of the bill are `billed`."""
        config = dict(name=name, state="open", projects=projects, kind=kind, permissions=dict(start=may, stop=may, delete=may),
                      **(dict(cloud=dict(account="a", place="z", name="dcp-" + name if kind else name)) if cloud else {}))
        self.put("machines", name=name, config=config, power=dict({"is": power}, **(dict(made=T0 + made) if made is not None else {})),
                 facts=dict(os="linux", arch="x86_64", cores=16, gb=64, reserve_gb=4, disk_gb=300, leaves=leaves, gpus=[dict(index=i, gb=g) for i, g in enumerate(gpus)]))
        for start, end in on:
            self.samples(name, start, end, gpus=[dict(index=i, use=0, used_gb=0, pool_gb=0) for i in range(len(gpus))], **load)

    def samples(self, name, start, end, **load):
        for minute in range((T0 + int(start)) // M, (T0 + int(end)) // M):
            self.store.db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?)", (name, minute, encode(dict(
                dict(open=True, busy_cores=0, pool_cores=0, free_gb=60, pool_gb=0, disk_free_gb=200, disk_wanted_gb=30, people=0, gpus=[], state="open"), **load))))

    def billed(self, name, start, end, on=True, price=USD):
        self.put("power_spans", machine=name, since=T0 + start, until=None if end is None else T0 + end, price=price, **{"is": "on" if on else "off"})

    def job(self, machine, granted, ended, submitted=None, cores=8, gb=16, project="example/p", name="build", by="s1", why="exit", state="finished",
            attempt=1, id=None, peak=None, waits=(), **more):
        """One that ran `machine` from `granted` to `ended`, or with `ended` None still does."""
        job, submitted = id or next(self.ids), granted if submitted is None else submitted
        needs = dict(cores=cores, gb=gb, gpu=bool(more.get("gpu_gb")), gpu_gb=more.pop("gpu_gb", None), alone=more.pop("alone", False), risky=False, os="linux")
        if attempt == 1:
            self.put("jobs", id=job, key=str(job), submitted=T0 + submitted, state=state, attempt=1, ended=ended and T0 + ended, submission=dict(
                dict(project=project, name=name, command="make", by=by, needs=needs, asked=needs, worktree="w", background=False, limit_s=None, after=[], on=None), **more))
        end = dict(exit=0, why=why, began=T0 + granted, ended=T0 + (ended or 0), cpu_s=(ended or 0) * cores - granted * cores, peak_gb=gb)
        self.put("attempts", job=job, attempt=attempt, machine=machine, granted=T0 + granted, state="ended" if ended and why else "running" if why else "lost",
                 grant_body=dict(gpu=0 if needs["gpu"] else None), **(dict(end=end) if ended and why else {}))
        if ended and why == "exit":
            self.put("use_history", job=job, project=project, name=name, seconds=ended - granted, machine=machine, cores=(peak or (cores, gb))[0],
                     gb=(peak or (cores, gb))[1], gpu=0, gpu_gb=0, exit=0)
        for made, decision in waits:
            self.put("decisions", made=T0 + made, job=job, decision=dict(dict(job=job, machine=None, alternatives=[]), **decision))
        return job

    def report(self, start=0, end=24 * H):
        found = report(self.store, T0 + start, T0 + end)
        json.dumps(found, allow_nan=False)
        jobs = {c: sum(p["cost"].get(c, 0) for p in found["projects"]) for c in found["cost"]}
        for currency, cost in found["cost"].items():        # whatever else: nothing is lost between the machines and the projects
            self.assertAlmostEqual(cost["total"], jobs[currency] + cost["idle"] + cost["off"], 2)
            self.assertAlmostEqual(cost["total"], sum(m["cost"].get(currency, 0) for m in found["machines"]), 2)
        return found


class Cost(Record):
    def test_a_time_with_jobs_is_theirs_by_their_largest_share_and_the_rest_is_idle(self):
        self.machine("one")
        self.billed("one", 0, 4 * H)
        self.billed("one", 4 * H, None, on=False)
        self.job("one", 1 * H, 3 * H, cores=8, gb=8)                                    # half of its cores
        self.job("one", 2 * H, 3 * H, cores=1, gb=16, project="example/q", by="s2")       # a quarter of its memory
        found = self.report(end=14 * H)
        # hour 0: idle 2; 1: p 2; 2: p 2·(2/3), q 2·(1/3); 3: idle 2; 4–14: off 1
        self.assertEqual(found["cost"], {"USD": dict(total=9, jobs=4, idle=4, off=1)})
        self.assertEqual([(p["name"], p["jobs"], p["h"], p["cost"]["USD"]) for p in found["projects"]],
                         [("example/p", 1, 1.6667, 3.3333), ("example/q", 1, .3333, .6667)])
        self.assertEqual([(s["name"], s["project"]) for s in found["sessions"]], [("s1", "example/p"), ("s2", "example/q")])
        m, = found["machines"]
        self.assertEqual((m["on_h"], m["jobs_h"], m["idle_h"], m["off_h"], m["off_cost"], m["cores"]), (4, 2, 2, 10, {"USD": 1}, [8.5, 16]))

    def test_the_times_add_up_and_only_what_lies_in_them_counts(self):
        self.machine("one", made=-60, kind="big")
        self.billed("one", 0, 5 * H)
        self.job("one", H, 4 * H)
        parts = [self.report(a * H, b * H)["cost"]["USD"] for a, b in ((0, 2), (2, 5), (0, 5))]
        self.assertEqual([p["jobs"] for p in parts], [2, 4, 6])
        self.assertEqual(self.report(-H, 5 * H)["cost"]["USD"]["total"], 10.0333)         # with the minute before it was first seen

    def test_a_machine_added_by_hand_costs_the_pool_nothing_before_that(self):
        self.machine("one", made=-9 * 24 * H, on=[(-2 * H, H)])
        self.billed("one", 0, H)
        m, = self.report(-7 * 24 * H, H)["machines"]
        self.assertEqual((m["on_h"], m["unpriced_h"], m["cost"]), (3, 2, {"USD": 2}))        # what it told before its price was known

    def test_one_the_pool_made_has_no_time_before_it_was_made(self):
        self.machine("one", made=30, kind="big", on=[(0, H)])         # a sample stands for its whole minute
        self.billed("one", 40, None)
        self.assertEqual(self.report(-H, H)["unpriced"], [])

    def test_an_hour_begun_is_a_whole_one_where_the_cloud_says_so_and_only_in_the_time_it_ended_in(self):
        self.machine("one", power="gone", made=0, kind="big")
        self.billed("one", 30, 90 * M, price=dict(USD, currency="EUR", hourly=True, stops=False, on=1.0, off=1.0))
        self.job("one", 0, 90 * M)
        self.assertEqual(self.report()["cost"], {"EUR": dict(total=2, jobs=1.5, idle=.5, off=0)})
        self.assertEqual(self.report(0, H)["cost"]["EUR"]["total"], 1)

    def test_currencies_stay_apart_and_a_machine_without_a_price_has_its_hours(self):
        self.machine("one")
        self.machine("two")
        self.machine("own", on=[(0, 3 * H)], cloud=False)
        self.billed("one", 0, H)
        self.billed("two", 0, H, price=dict(USD, currency="EUR"))
        self.billed("two", H, 2 * H, price=dict(on=None, off=None, currency=None))
        for name in ("one", "two", "own"):
            self.job(name, 0, H)
        found = self.report()
        self.assertEqual({c: p["total"] for c, p in found["cost"].items()}, {"USD": 2, "EUR": 2})
        self.assertEqual(found["unpriced"], ["own", "two"])
        own = next(m for m in found["machines"] if m["name"] == "own")
        self.assertEqual((own["on_h"], own["jobs_h"], own["unpriced_h"], own["cost"]), (3, 1, 3, {}))
        self.assertEqual((found["projects"][0]["h"], found["projects"][0]["unpriced_h"]), (3, 1))

    def test_a_run_its_machine_went_away_under_ends_with_the_machine(self):
        self.machine("one")
        self.machine("two")
        self.billed("one", 0, H)
        self.billed("two", 0, None)
        job = self.job("one", 0, 3 * H, why=None)
        self.job("two", 2 * H, 3 * H, attempt=2, id=job)
        found = self.report(end=4 * H)
        self.assertEqual([(m["name"], m["jobs_h"]) for m in found["machines"]], [("two", 1), ("one", 1)])
        self.assertEqual([(c["job"], c["machine"], c["cost"]) for c in found["cut_short"]], [(job, "one", {"USD": 2})])
        self.assertEqual(found["projects"][0]["jobs"], 1)

    def test_a_job_from_long_ago_is_there_while_it_ran_and_what_it_waited_for(self):
        self.machine("one", on=[(0, 24 * H)])
        self.machine("two", on=[(0, 24 * H)])
        self.billed("one", -200 * H, None)
        first = self.job("two", -199 * H, 23 * H, submitted=-200 * H, cores=1, name="first")
        self.job("one", -100 * H, 23.5 * H, submitted=-110 * H, cores=16)
        self.job("one", 23.5 * H, 23.6 * H, submitted=-109 * H, after=[dict(job=first, path=None)])
        self.job("one", -120 * H, -110 * H)
        found = self.report(23 * H)
        self.assertEqual(found["cost"], {"USD": dict(total=2, jobs=1.2, idle=.8, off=0)})
        self.assertEqual(found["waits"], dict(jobs=1, waited=1, s=30 * M, starting_s=0, wasted=1, wasted_s=30 * M))    # on two, once its job was over
        self.store.db.execute("UPDATE jobs SET state='lost',ended=? WHERE id=2", (T0 - 90 * H,))        # it told its end after all
        self.assertEqual(self.report(23 * H)["cost"]["USD"]["jobs"], 1.2)

    def test_what_still_runs_costs_until_now(self):
        self.machine("one")
        self.billed("one", 0, None)
        self.job("one", 23 * H, None, state="running")
        self.assertEqual(self.report(end=99 * H)["cost"]["USD"], dict(total=48, jobs=2, idle=46, off=0))
        with self.assertRaises(ValueError):
            report(self.store, self.at, self.at + 1)


class Waste(Record):
    """`one` has a job that takes 16 cores until 30 min; what waits for it could have run on `two`."""

    def setUp(self):
        super().setUp()
        self.short = mock.patch("pool.coord.report.SHORT_S", 1e9)      # no start is a cold one, but in the test of it
        self.short.start()
        self.addCleanup(self.short.stop)
        self.machine("one", on=[(0, 3 * H)])
        self.long = self.job("one", 0, 30 * M, cores=16, name="long")

    def waited(self, submitted=5 * M, granted=30 * M, ended=40 * M, **more):
        return self.job("one", granted, ended, submitted=submitted, **more)

    def waste(self):
        return [(w["job"], w["better"], w["lost_s"]) for w in self.report()["waste"]]

    def test_room_on_another_machine_is_named_with_the_time_it_would_have_saved(self):
        self.machine("two", on=[(0, 3 * H)])
        job = self.waited(waits=[(5 * M, dict(finish=T0 + 20 * M, reason=dict(kind="cores", machine="one", holders=[self.long], until=T0 + 10 * M, text="one: cores held"),
                                              alternatives=[dict(machine="two", finish=T0 + 21 * M)]))])
        found = self.report()
        w, = found["waste"]
        self.assertEqual((w["job"], w["machine"], w["better"], w["at"], w["lost_s"], w["waited_s"]), (job, "one", "two", T0 + 5 * M, 25 * M, 25 * M))
        self.assertEqual((w["cause"], w["why"]), ("forecast", "one was expected to end it 20 min sooner than it did: job 1 ran 20 min longer there than expected"))
        self.assertEqual(found["waits"], dict(jobs=2, waited=1, s=25 * M, starting_s=0, wasted=1, wasted_s=25 * M))

    def test_a_reason_the_pool_had_is_given_as_it_was(self):
        self.machine("two", on=[(0, 3 * H)])
        self.waited(waits=[(5 * M, dict(finish=T0 + 20 * M, reason=dict(kind="local-rule", machine="two", holders=[], until=None, text="two: a rule; waiting to retry.")))])
        w, = self.report()["waste"]
        self.assertEqual(w["cause"], "forecast")
        self.store.db.execute("UPDATE decisions SET decision=json_set(decision,'$.finish',NULL)")
        w, = self.report()["waste"]
        self.assertEqual((w["cause"], w["why"]), ("local-rule", "two: a rule; waiting to retry."))

    def test_the_same_room_is_not_counted_for_two(self):
        self.machine("two", on=[(0, 3 * H)])
        first = self.waited(cores=10)
        self.waited(cores=10, submitted=6 * M, granted=41 * M, ended=51 * M)            # at 15 min, after the first: 26 min sooner
        third = self.waited(cores=10, submitted=7 * M, granted=26 * M, ended=36 * M)    # at 25 min: a minute sooner, too little to tell
        self.assertEqual(self.waste(), [(first + 1, "two", 26 * M), (first, "two", 25 * M)])
        self.assertNotIn(third, [w[0] for w in self.waste()])

    def test_room_that_others_really_used_or_that_was_not_offered_is_none(self):
        self.machine("two", on=[(0, 3 * H)])
        self.job("two", 0, 8 * M, cores=16, name="long")
        self.job("two", 15 * M, 60 * M, cores=16, name="long")
        self.waited()                       # ten minutes don't fit between
        self.assertEqual(self.waste(), [])
        self.samples("one", 0, 3 * H)
        self.machine("off", on=[(0, 4 * M)])
        self.machine("closed", on=[(0, 3 * H)], open=False)
        self.machine("draining", on=[(0, 3 * H)], state="draining")
        self.machine("others", on=[(0, 3 * H)], free_gb=12)
        self.machine("theirs", on=[(0, 3 * H)], projects=["example/q"])
        self.machine("full", on=[(0, 3 * H)], disk_free_gb=10)
        self.assertEqual(self.waste(), [])

    def test_memory_that_the_pool_itself_used_is_not_somebody_elses(self):
        self.machine("two", on=[(0, 3 * H)], free_gb=20, pool_gb=40, busy_cores=8, pool_cores=8)
        self.job("two", 0, 3 * H, cores=8, gb=40, name="long")
        job = self.waited(gb=20)
        self.assertEqual(self.waste(), [(job, "two", 25 * M)])
        self.waited(gb=24, name="wide")         # 60 less 40 leave 20
        self.assertEqual(len(self.waste()), 1)

    def test_processors_that_the_jobs_used_just_then_were_not_free_whatever_their_average(self):
        self.machine("two", on=[(0, 20 * M)], busy_cores=12, pool_cores=12)
        self.samples("two", 20 * M, 3 * H)
        long = self.job("two", 0, 3 * H, cores=16, name="long")
        self.store.db.execute("UPDATE attempts SET end=json_set(end,'$.cpu_s',?) WHERE job=?", (3 * H, long))
        job = self.waited(submitted=2 * M)
        self.assertEqual(self.waste(), [(job, "two", 10 * M)])

    def test_a_cold_start_a_slower_machine_and_copies_are_counted_against_the_other_place(self):
        self.short.stop()
        self.addCleanup(self.short.start)
        self.machine("two", on=[(0, 3 * H)])
        job = self.waited(limit_s=600)                              # its ten minutes would be 4 min longer there: nothing of its project ran there
        self.assertEqual(self.waste(), [(job, "two", 21 * M)])
        self.put("use_history", job=0, project="example/p", name="build", seconds=1200, machine="two", cores=8, gb=16, gpu=0, gpu_gb=0)
        self.put("jobs", id=0, key="0", submitted=T0 - 90 * H, ended=T0 - 89 * H, state="finished", submission={})
        self.assertEqual(self.waste(), [(job, "two", 15 * M - 14)])     # known there, twice as slow, and another worktree
        made = self.job("one", 0, 2 * M, cores=1, gb=1, name="made")
        fed = self.waited(cores=8, name="fed", granted=30 * M, ended=31 * M, after=[dict(job=made, path="bin")])
        self.assertIn((fed, "two", 25 * M - 10), self.waste())

    def test_its_own_machine_was_cold_before_the_work_that_warmed_it(self):
        self.short.stop()
        self.addCleanup(self.short.start)
        warms = self.job("one", 40 * M, 50 * M, cores=4, project="example/q", worktree="w")
        job = self.job("one", 60 * M, 70 * M, submitted=35 * M, limit_s=600, project="example/q")
        w, = self.report()["waste"]     # cold at 35 min it ends at 49; warm at 50, at 60
        self.assertEqual((w["job"], w["at"], w["lost_s"]), (job, T0 + 35 * M, 21 * M))
        self.store.db.execute("UPDATE jobs SET submitted=? WHERE id=?", (T0 + 49 * M, job))
        w, = self.report()["waste"]     # cold at 49 it would end at 63, warm a minute later at 60
        self.assertEqual((w["at"], w["lost_s"], warms), (T0 + 50 * M, 10 * M, job - 1))

    def test_a_job_that_is_to_be_alone_is_not_offered_a_machine_that_others_use(self):
        self.machine("two", on=[(0, 3 * H)], gpus=[24])
        job = self.waited(alone=True)
        self.assertEqual(self.waste(), [(job, "two", 25 * M)])
        busy = [dict(index=0, use=1, used_gb=0, pool_gb=0)]
        self.samples("two", 0, 14 * M, gpus=busy)
        self.assertEqual(self.waste(), [(job, "two", 16 * M)])          # from the 14th minute
        self.samples("two", 14 * M, 16 * M, gpus=[dict(busy[0], use=0)])
        self.samples("two", 16 * M, 3 * H, gpus=[dict(busy[0], use=0)], busy_cores=1)
        self.assertEqual(self.waste(), [])                              # two minutes of quiet are not enough

    def test_load_from_outside_that_comes_later_slows_a_job_down_too(self):
        self.machine("two", on=[(0, 11 * M)])
        self.samples("two", 11 * M, 3 * H, busy_cores=16)
        job = self.waited()
        self.assertEqual(self.waste(), [(job, "two", 20 * M)])          # 16 and its 8 on 16 processors: 15 min instead of 10

    def test_a_machine_that_had_room_itself_is_named_too(self):
        job = self.job("one", 60 * M, 70 * M, submitted=40 * M)
        self.assertEqual(self.waste(), [(job, "one", 20 * M)])

    def test_who_waits_for_an_earlier_job_or_its_workspace_or_in_the_background_waits_for_no_machine(self):
        self.machine("two", on=[(0, 3 * H)])
        self.waited(after=[dict(job=self.long, path=None)])
        self.waited(background=True)
        self.assertEqual(self.report()["waits"]["waited"], 0)
        self.waited(**{"in": self.long})
        found = self.report()
        self.assertEqual((found["waits"]["waited"], found["waste"]), (1, []))

    def test_a_card_has_room_by_its_memory_and_its_time(self):
        self.machine("three", on=[(0, 3 * H)], gpus=[24])
        self.machine("four", on=[(0, 3 * H)], gpus=[24])
        self.job("three", 0, 30 * M, gpu_gb=20, cores=1, name="render")
        self.job("four", 0, 10 * M, gpu_gb=20, cores=1, name="render")
        job = self.job("three", 30 * M, 31 * M, submitted=5 * M, gpu_gb=8, cores=1, name="r")
        self.assertEqual(self.waste(), [(job, "four", 20 * M)])


class Else(Record):
    def test_who_asks_for_much_more_than_he_uses(self):
        self.machine("one")
        self.billed("one", 0, None)
        for n in range(3):
            self.job("one", n * H, (n + 1) * H, cores=8, gb=32, peak=(7, 3 + n))
            self.job("one", n * H, (n + 1) * H, cores=2, gb=4, peak=(.1, .1), name="small")
        self.job("one", 3 * H, 4 * H, cores=16, gb=32, peak=(1, 1), name="twice")
        for n in range(3):
            self.job("one", 4 * H + n, 4 * H + n + 1, cores=16, gb=32, peak=(0, 0), name="ended at once")
        self.assertEqual(self.report()["asked"], [dict(project="example/p", name="build", runs=3, gb=[32, 4])])

    def change(self, machine, what, made, ended, state="done", error="", why=""):
        self.put("changes", id=next(self.ids) + 1000, machine=machine, what=what, made=T0 + made, ended=T0 + ended, state=state, error=error, step={}, why=why)

    def test_what_was_used_of_what_was_there_and_why_it_was_there(self):
        self.machine("big-1", on=[(0, H)], kind="big", pool_cores=4, busy_cores=4, load_cores=2, free_gb=48)
        self.billed("big-1", 0, None)
        self.samples("big-1", H, 2 * H, pool_cores=16, busy_cores=16, load_cores=9)
        job = self.job("big-1", 0, 2 * H, name="render")
        self.change("big-1", "create", 0, M, why=f"for jobs {job}, 999")
        self.at = T0 + 2 * H
        found = self.report(end=2 * H)
        self.assertEqual(found["used"], dict(cores=[6 + 16, 32], gb=[16 + 4, 128]))
        self.assertEqual(found["made"], [dict(machine="big-1", what="create", at=T0, why=f"for jobs {job}, 999",
                                              jobs=[dict(job=job, name="render", project="example/p")])])

    def test_a_job_that_waited_while_its_machine_came_up(self):
        self.machine("big-1", kind="big")
        self.change("big-1", "create", 5 * M, 9 * M)
        self.change("big-1", "start", 6 * H, 6 * H + M)
        self.job("big-1", 10 * M, 20 * M, submitted=4 * M)
        self.job("big-1", 10 * M, 20 * M, submitted=8 * M)
        found = self.report()
        self.assertEqual(found["starts"], [dict(what="create", name="big", times=1, took_s=4 * M, jobs=2, waited_s=5 * M),
                                           dict(what="start", name="big", times=1, took_s=M, jobs=0, waited_s=0)])
        self.assertEqual(found["waits"]["starting_s"], 5 * M)

    def test_a_job_that_waited_twice_for_the_same_machine_waited_for_both(self):
        self.machine("s", cloud=True)
        self.change("s", "start", 0, 4 * M)
        job = self.job("s", 4 * M, 5 * M, submitted=2 * M, why=None)
        self.change("s", "start", 6 * M, 9 * M)
        self.job("s", 9 * M, 20 * M, attempt=2, id=job)
        found = self.report()
        self.assertEqual(found["starts"], [dict(what="start", name="s", times=2, took_s=3.5 * M, jobs=1, waited_s=5 * M)])

    def test_starts_that_failed(self):
        self.machine("big-1", kind="big", power="gone")
        self.change("big-1", "create", 0, M, "failed", "unavailable: no room")
        self.assertEqual(self.report()["failed_starts"], [dict(what="create", name="big", at=T0 + M, error="unavailable: no room")])

    def test_a_machine_that_stood_idle_for_long_and_why(self):
        for name, more in (("seen", dict(people=1)), ("used", dict(busy_cores=3)), ("kept", dict(may=False)), ("old", dict(leaves=False)), ("odd", {})):
            self.machine(name, on=[(0, 10 * H)], **more)
            self.billed(name, 0, 10 * H)
            self.job(name, 2 * H, 3 * H)
            self.job(name, 3.5 * H, 4 * H)
        self.assertEqual([(g["machine"], g["h"], g["cost"]["USD"], g["why"]) for g in sorted(self.report()["idle"], key=lambda g: g["machine"])], [
            ("kept", 8, 16, "the pool may not switch it off"), ("odd", 8, 16, None), ("old", 8, 16, "its runner is too old to be asked whether it can go"),
            ("seen", 8, 16, "somebody was connected"), ("used", 8, 16, "work from outside the pool ran there")])


class Told(Record):
    def text(self, *args):
        self.asked = []

        def call(method, path, timeout):
            self.asked.append(path)
            return json.loads(json.dumps(report(self.store, *(float(part.partition("=")[2]) for part in path.partition("?")[2].split("&")))))
        with mock.patch("builtins.print") as printed, mock.patch.object(told.time, "time", lambda: self.at), mock.patch.dict(
                "os.environ", TZ="UTC"):
            time.tzset()
            self.addCleanup(time.tzset)
            told.report(SimpleNamespace(call=call), cli.parser().parse_args(["report", *args]))
        return printed.call_args[0][0]

    def test_the_agents_hosts_are_told_beside_the_pool(self):
        self.machine("one")
        self.billed("one", 0, 10 * H)
        hetzner = dict(on=.3, off=.3, currency="EUR", stops=False, hourly=True)
        for name, start, end, price in (("dc-a", 0, None, USD), ("dc-b", 2 * H, 3.5 * H, hetzner), ("dc-c", 0, None, {})):
            self.put("host_spans", account="a", name=name, made=T0 + int(start), since=T0 + start, until=None if end is None else T0 + end,
                     about=dict(type="t", owner="abc123" if name == "dc-a" else None), price=price, **{"is": "on"})
        for start, end, on in ((2, 2.25, "on"), (2.25, 2.5, "off"), (2.5, None, "on")):      # switched, and still there: no hour of it is rounded up
            self.put("host_spans", account="a", name="dc-d", made=T0 + 2 * H, since=T0 + start * H, until=end and T0 + end * H, about=dict(type="t", owner=None), price=hetzner, **{"is": on})
        self.assertEqual(next(h["cost"] for h in self.report(end=3 * H)["hosts"] if h["name"] == "dc-d"), {"EUR": .3})
        self.store.db.execute("DELETE FROM host_spans WHERE name='dc-d'")
        for args in ((), ("--brief",)):
            text = self.text("--since", "1d", *args)
            self.assertIn("agents' hosts, beside that: $48.00 and €0.60 for 3 machines:\n    dc-a (by abc123): $48.00, 1d on\n"
                          "    dc-b: €0.60, 1h30m on, gone since\n    dc-c: not known, 1d on\n", text + "\n")
            self.assertIn("$20.00 in the 1d", text)

    def test_what_a_person_reads(self):
        self.machine("one", on=[(0, 10 * H)], people=1)
        self.machine("desk", on=[(0, 10 * H)], cloud=False)
        self.billed("one", 0, 10 * H)
        self.billed("one", 10 * H, None, on=False)
        self.job("one", 0, 30 * M, cores=16, name="long")
        self.job("one", 30 * M, H, submitted=0, name="build " + "x" * 90, waits=[(1, dict(reason=dict(kind="cores", text="one: cores held by #1", machine="one", holders=[1])))])
        text = self.text("--since", "1d")
        lines = text.splitlines()
        self.assertEqual(lines[0], "$21.40 in the 1d since Fri 08:00: $2.00 while jobs ran, $18.00 while machines stood without one,")
        for line in ("  1 job could have ended sooner, by 25m in all, in room that stood free:", "not in it: no price is known for desk (10h on, 0s of it with jobs)",
                     "waiting: 1 of 2 jobs waited over a minute, 30m in all"):
            self.assertIn(line, lines)
        self.assertIn("idle: one stood 9h without a job ($18.00)", text)
        self.assertNotIn("failed", text)
        self.assertLessEqual(max(map(len, lines)), 100)
        self.assertIn("used of the 20h that machines were on: 0% of their processors and 6% of their memory", lines)
        self.assertEqual(self.text("--since", "1d", "--brief").splitlines(), lines[:lines.index("waiting: 1 of 2 jobs waited over a minute, 30m in all") + 1])
        mine = self.text("--project", "example/p", "--since", "1d")
        self.assertIn("example/p: 2 jobs, 1h of machine time, $2.00", mine)
        self.assertNotIn("$21", mine)
        self.assertEqual(self.text("--project", "example/none"), "no job of example/none ran in the 7d since 2027-01-09 08:00")
        self.assertEqual(set(json.loads(self.text("--json", "--project", "example/p"))),
                         {"from", "to", "projects", "sessions", "waste", "asked", "cut_short", "first", "first_jobs"})

    def test_cards_that_jobs_kept_idle(self):
        self.machine("one", on=[(0, 10 * H)], gpus=(24,))
        for k, (off, used) in enumerate(((3000, 60), (0, 3540))):
            job = self.job("one", k * H, (k + 1) * H, name=f"films {k}", gpu_gb=4)
            self.store.db.execute("UPDATE attempts SET end=json_set(end,'$.gpu_off_s',?,'$.gpu_s',?) WHERE job=?", (off, used, job))
        self.job("one", 3 * H, 4 * H, gpu_gb=4)         # of a runner that doesn't tell
        cards = self.report()["cards"]
        self.assertEqual((cards["jobs"], cards["h"], cards["off_h"], cards["used_h"]), (2, 2, .8333, 1))
        self.assertEqual([(m["job"], m["off_h"]) for m in cards["most"]], [(1, .8333)])
        text = self.text("--since", "1d")
        self.assertIn("graphics cards: 2 jobs had one for 2h in all and used 50% of its time; for 50m nothing of theirs was", text)
        self.assertIn("    1 films 0 (s1): 50m of 1h", text)

    def test_what_was_copied_between_machines(self):
        self.machine("one", on=[(0, 10 * H)])
        for k, gb in enumerate((8, 4.5, .2)):
            job = self.job("one", k * H, (k + 1) * H, name="films" if k < 2 else "small")
            self.store.db.execute("UPDATE attempts SET report=json_object('workspace',json_object('copied_gb',?)) WHERE job=?", (gb, job))
        self.assertEqual([(m["name"], m["gb"], m["runs"]) for m in self.report()["copied"]["most"]], [("films", 12.5, 2), ("small", .2, 1)])
        text = self.text("--since", "1d")
        self.assertIn("copied: 13 GB of outputs went from machine to machine", text)
        self.assertIn("    films (s1): 12.5 GB in 2 runs", text)

    def test_what_left_the_clouds_machines(self):
        for name, zone in (("one", "us-west4-a"), ("two", "asia-east1-a")):
            self.machine(name, on=[(0, 4 * H)])
            self.store.db.execute("UPDATE machines SET facts=json_set(facts,'$.cloud',json(?)) WHERE name=?",
                                  (json.dumps({"name": "google", "network": "n", "zone": zone}), name))
        job = self.job("two", H, 2 * H, name="films")
        self.store.db.execute("UPDATE attempts SET report=json_object('workspace',json_object('copied_gb',20)),grant_body=json(?)",
                              (json.dumps({"inputs": [{"machine": "one", "job": 7, "path": "bin"}]}),))
        for k, gb in enumerate((100, 130, 140, 5, 15)):        # it started again before the fourth
            self.store.db.execute("UPDATE samples SET sample=json_set(sample,'$.sent_gb',?) WHERE machine='one' AND minute=?", (gb, (T0 + k * H // 2) // 60))
        found = self.report()
        self.assertEqual((found["copied"]["usd"], found["sent"]["gb"], found["sent"]["most"][0]["machine"]), (1.6, 55, "one"), job)
        self.assertIn("network, not in that sum: 55 GB left the clouds' machines, $6.60 at the most; 20 GB of it, about $1.60, outputs that jobs elsewhere "
                      "read. Most left one (55 GB)", " ".join(self.text("--since", "1d", "--brief").split()))

    def test_starts_that_all_failed_are_told_without_any_machine(self):
        self.machine("big-1", kind="big", power="gone")
        self.put("changes", id=9, machine="big-1", what="create", made=T0, ended=T0 + M, state="failed", error="quota: none", step={}, why="")
        lines = self.text("--since", "1d").splitlines()
        self.assertRegex(lines[0], "^no machine was on")
        self.assertRegex(lines[1], "^failed: big did not come up 1 time, .*: quota: none$")

    def test_since(self):
        self.assertEqual(self.text("--since", "2h"), "no machine was on in the 2h since 06:00")
        for wrong in ("soon", "2027-13-01", "2099-01-01"):
            with self.assertRaises(told.ClientError):
                self.text("--since", wrong)


if __name__ == "__main__":
    unittest.main()
