"""When one more machine is worth it, and which."""

import copy
import unittest

import _path  # noqa: F401
from pool.coord.grow import Option, grow
from pool.coord.plan import plan
from test_pool_plan import NOW, active, host, job


def kind(name="big", up=180, price=1, left=9, projects=("*",), **size):
    m = host(name, **size)
    m.ready, m.kind, m.projects = NOW + up, name, list(projects)
    return Option("create", name, m, price, left)


def stopped(name="s", up=60, price=1, **size):
    there = host(name, **size)
    there.away = ("switched off", True)
    back = copy.deepcopy(there)
    back.away, back.ready = None, NOW + up
    return there, Option("start", name, back, price)


class Growth(unittest.TestCase):
    def names(self, jobs, machines, options, **asked):
        given = copy.deepcopy((jobs, machines, options))
        found = grow(NOW, jobs, machines, [], options, **asked)
        self.assertEqual(given, (jobs, machines, options))
        return [option.name for option, _ in found]

    def full(self, seconds=3600):
        return [active(job(1, cores=8, gb=16, seconds=seconds), cores=8, gb=16)]

    def test_work_that_would_wait_an_hour_asks_for_one_machine_and_no_second(self):
        jobs = [*self.full(), job(2, cores=8, gb=8, seconds=600)]
        found = grow(NOW, jobs, [host()], [], [kind()])
        self.assertEqual([(o.name, helped) for o, helped in found], [("big", [2])])
        coming = kind().machine
        coming.name = "big-1"
        self.assertEqual(self.names(jobs, [host(), coming], [kind()]), [])
        # and none either while it is late, so that its time is always a little ahead
        coming.ready = NOW + 30
        self.assertEqual(self.names(jobs, [host(), coming], [kind(up=60)]), [])

    def test_the_job_waits_on_the_machine_that_is_coming_and_says_so(self):
        coming = kind().machine
        coming.name = "big-1"
        d = plan(NOW, [*self.full(), job(2, cores=8, gb=8, seconds=600)], [host(), coming], [])[0]
        self.assertIsNone(d.machine)
        self.assertEqual((d.reason["kind"], d.reason["machine"], d.reason["until"]), ("starting", "big-1", NOW + 180))

    def test_room_that_is_free_soon_is_waited_for(self):
        self.assertEqual(self.names([*self.full(seconds=200), job(2, cores=8, gb=8, seconds=600)], [host()], [kind()]), [])

    def test_background_work_asks_by_itself_and_for_one(self):
        jobs = [*self.full(), *(job(n, cores=8, gb=8, seconds=600, background=True, age=7200) for n in (2, 3))]
        self.assertEqual(self.names(jobs, [host()], [kind()]), [])
        self.assertEqual(self.names(jobs, [host()], [kind()], background=True), ["big"])
        self.assertEqual(self.names([*self.full(), job(2, cores=8, gb=8, seconds=600)], [host()], [kind()], background=True), [])
        self.assertEqual(self.names([*self.full(), job(2, cores=8, gb=8, seconds=600, background=True, age=7000)], [host()], [kind()], background=True), [])

    def test_nobody_asks_for_a_machine_because_background_work_has_the_processors(self):
        jobs = [active(job(1, cores=8, gb=8, seconds=3600, background=True), cores=8, gb=8), job(2, cores=8, gb=8, seconds=600)]
        self.assertEqual(self.names(jobs, [host()], [kind()]), [])

    def test_a_continuation_starts_its_own_machine_but_never_a_new_one(self):
        there, back = stopped()
        there.workspaces = back.machine.workspaces = [dict(id="w", project="p", worktree="tree", job=1, attempt=1, busy=False)]
        later = job(2)
        later.machine, later.workspace = "s", "w"
        self.assertEqual(self.names([later], [there], [kind(), back]), ["s"])
        self.assertEqual(self.names([later], [there], [kind()]), [])

    def test_a_project_grows_only_into_its_kinds(self):
        jobs = [job(2, cores=8, gb=8, seconds=600)]
        self.assertEqual(self.names(jobs, [], [kind(projects=["other"])]), [])
        self.assertEqual(self.names(jobs, [], [kind(projects=["p"])]), ["big"])

    def test_a_job_too_large_for_every_kind_asks_for_none(self):
        self.assertEqual(self.names([job(2, cores=64, gb=8)], [host()], [kind()]), [])

    def test_a_stopped_machine_comes_before_a_new_one_and_the_cheaper_of_two_alike(self):
        there, back = stopped(up=100)
        jobs = [*self.full(), job(2, cores=8, gb=8, seconds=600)]
        self.assertEqual(self.names(jobs, [host(), there], [kind(up=60), back]), ["s"])
        self.assertEqual(self.names(jobs, [host()], [kind("dear", up=60, price=3), kind("cheap", up=90, price=1)]), ["cheap"])

    def test_a_kind_that_is_made_only_for_who_has_waited_long(self):
        dear = kind()
        dear.after = 3600
        for age, made in (600, []), (3600, ["big"]):
            self.assertEqual(self.names([*self.full(), job(2, cores=8, gb=8, seconds=600, age=age)], [host()], [dear]), made)

    def test_much_work_gets_several_up_to_what_the_kind_may_have(self):
        jobs = [*self.full(), *(job(n, cores=8, gb=8, seconds=600) for n in range(2, 6))]
        self.assertEqual(len(self.names(jobs, [host()], [kind()])), 4)
        self.assertEqual(len(self.names(jobs, [host()], [kind(left=2)])), 2)

    def test_a_card(self):
        jobs = [job(2, gpu_gb=8, seconds=60)]
        self.assertEqual(self.names(jobs, [host()], [kind("cpu"), kind("card", cards=[24])]), ["card"])


if __name__ == "__main__":
    unittest.main()
