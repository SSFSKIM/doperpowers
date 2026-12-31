"""The queue, including snapshots with answers we know and random calendars."""

import copy
import dataclasses
import random
import unittest

import _path  # noqa: F401
from pool.coord.plan import copy_price, plan
from pool.coord.plan_api import History, Job, Machine

NOW = 10_000


def host(name="a", cores=8, gb=20, cards=()):
    facts = dict(os="linux", cores=cores, gb=gb, reserve_gb=4, disk_gb=200,
                 gpus=[dict(index=i, gb=size) for i, size in enumerate(cards)])
    now = dict(open=True, why="", busy_cores=0, pool_cores=0, free_gb=gb, disk_free_gb=80,
               gpus=[dict(index=i, use=0, used_gb=0, pool_gb=0) for i in range(len(cards))])
    return Machine(name, facts, now, heard=NOW)


def job(n, cores=1, gb=1, gpu_gb=0, seconds=180, alone=False, risky=False,
        age=0, first=False, project="p", **kwargs):
    needs = dict(os="linux", cores=cores, gb=gb, gpu=bool(gpu_gb), gpu_gb=gpu_gb, alone=alone, risky=risky)
    sub = dict(project=project, worktree="tree", command="run", name=f"task{n}", needs=needs,
               limit_s=seconds, background=False, on=None)
    sub.update(kwargs)
    return Job(n, sub, NOW - age, first=first)


def active(j, elapsed=30, machine="a", card=None, **use):
    j.machine, j.gpu, j.state, j.began, j.use = machine, card, "running", NOW - elapsed, use
    return j


def workspace(busy=False):
    return dict(id="w", project="p", worktree="tree", commit="c", job=42, attempt=1, busy=busy)


class Placement(unittest.TestCase):
    def decide(self, jobs, machines=None, history=()):
        return {d.job: d for d in plan(NOW, jobs, machines or [host()], history)}

    def test_a_free_card_elsewhere(self):
        a, b = host("worker-0", cards=[12]), host("worker-1", cards=[12])
        jobs = [job(i, gpu_gb=4) for i in range(1, 8)]
        d = self.decide(jobs, [a, b])
        self.assertEqual(sorted(v.machine for v in d.values() if v.machine), ["worker-0"] * 3 + ["worker-1"] * 3)
        reason = d[7].reason
        self.assertIn(reason["kind"], ("gpu", "gpu-memory"))
        self.assertIn(reason["machine"], reason["text"])
        self.assertEqual(reason["until"], NOW + 180)
        self.assertEqual(set(reason["holders"]), {i for i in d if d[i].machine == reason["machine"]})

    def test_one_peak_does_not_reserve_the_card_forever_but_repeated_peaks_count(self):
        # A single busy run has weak predictive value. Ongoing work can
        # use the remaining share; repeated full use is different.
        h = History("p", "task2", 60, "a", 1, 2, .98, 2)
        jobs = [active(job(1, gpu_gb=2), card=0, gpu=.35), job(2, gpu_gb=2)]
        m = host(cards=[24])
        self.assertEqual(self.decide(jobs, [m], [h])[2].machine, "a")
        self.assertEqual(self.decide(jobs, [m], [h] * 20)[2].reason["kind"], "gpu")

    def test_a_part_of_a_machine_takes_so_many_and_none_that_wants_it_whole(self):
        part = host(cards=[12])
        part.facts["share"] = {"jobs": 2}
        run = active(job(1, gpu_gb=1), card=0, gpu=.1)
        d = self.decide([run, job(2), job(3), job(4, alone=True), job(5, gpu_gb=1, risky=True)], [part])
        self.assertEqual((d[2].machine, d[3].machine), ("a", None))
        self.assertEqual((set(d[3].reason["holders"]), d[3].reason["until"]), ({1, 2}, NOW + 150))
        self.assertEqual([d[i].reason["kind"] for i in (4, 5)], ["none-fits"] * 2)

    def test_a_part_may_take_only_what_ends_soon(self):
        part = host(cards=[12])
        part.facts["share"] = {"jobs": 4, "limit_s": 1200}
        jobs = [job(i) for i in range(1, 4)]
        for j, limit in zip(jobs, (1200, 1201, None)):
            j.submission["limit_s"] = limit
        d = self.decide(jobs, [part])
        self.assertEqual([d[i].machine for i in (1, 2, 3)], ["a", None, None])
        self.assertIn("--limit of 20m or less", d[3].reason["text"])

    def test_a_machine_that_keeps_its_own_line_gets_all_that_may_run_there(self):
        mac = host(cards=[12])
        mac.facts.update(line=True, share={"jobs": None, "limit_s": 1200})
        mac.now.update(load_cores=99, busy_cores=99, free_gb=0)
        jobs = [active(job(1, cores=8, gb=14)), *(job(i, cores=8, gb=14) for i in (2, 3)), job(4, alone=True), job(5, gpu_gb=9), job(6, gpu_gb=9), job(7)]
        for j in jobs:
            j.submission["limit_s"] = None if j.id == 7 else 600
        d = self.decide(jobs, [mac])
        self.assertEqual([d[i].machine for i in range(2, 8)], ["a"] * 5 + [None])
        self.assertEqual([d[i].workspace for i in range(2, 7)], [None] * 5)

    def test_a_job_for_a_card_hears_of_the_machines_that_have_one(self):
        d = self.decide([job(1, gpu_gb=20)], [host("a", cards=[12]), host("b")])
        self.assertEqual(d[1].reason["machine"], "a")

    def test_a_refused_job_hears_what_to_change_for_the_machine_that_comes_nearest(self):
        mac = host("mac")
        mac.facts.update(os="macos", line=True, share={"jobs": None, "limit_s": 1200})
        j = job(1, seconds=None)
        j.submission["needs"]["os"] = "macos"
        for machines in ([mac, host("b")], [host("b"), mac]):
            self.assertIn("mac: its line goes by the time each job may take: give it a --limit", self.decide([j], machines)[1].reason["text"])

    def test_disappearing_gpu_does_not_lose_the_rest_of_the_grant(self):
        run = active(job(1, gb=14, gpu_gb=4), card=0)
        d = self.decide([run, job(2, gb=4)], [host()])
        self.assertEqual(d[2].reason["kind"], "memory")
        self.assertEqual(d[2].reason["holders"], [1])

    def test_card_memory_is_per_card(self):
        m = host(cards=[12, 8])
        run = active(job(1, gpu_gb=8), card=0, gpu=.1)
        d = self.decide([run, job(2, gpu_gb=5), job(3, gpu_gb=5), job(4)], [m])
        self.assertEqual(d[2].gpu, 1)
        self.assertIsNone(d[3].machine)
        self.assertEqual(d[4].machine, "a")

    def test_reported_processor_load_not_figures_but_memory_is_always_by_limit(self):
        m = host()
        run = active(job(1, cores=8, gb=12), cores=1, gb=2)
        m.now.update(busy_cores=4, pool_cores=1, free_gb=12)  # 3 cores, 6 GB outside
        d = self.decide([run, job(2, cores=3, gb=2), job(3, gb=1)], [m])
        self.assertEqual(d[2].machine, "a")
        self.assertEqual(d[3].reason["kind"], "memory")
        self.assertIn(1, d[3].reason["holders"])
        stretched = self.decide([run, job(4, cores=5)], [m])[4]
        self.assertEqual(stretched.machine, "a")
        self.assertGreater(stretched.stretch, 1)
        run.began = NOW - 5
        self.assertIsNone(self.decide([run, job(2)], [m])[2].machine)
        run.state, run.began = "granted", None
        self.assertIsNone(self.decide([run, job(2)], [m])[2].machine)

    def test_outside_processors_slow_us_down_but_do_not_make_us_queue(self):
        a, b = host(), host("b")
        a.now.update(busy_cores=8, load_cores=24)
        d = self.decide([job(1, cores=8, seconds=60)], [a])[1]
        self.assertEqual(d.machine, "a")
        self.assertEqual(d.stretch, 4)
        self.assertEqual(d.finish, NOW + 240)
        d = self.decide([job(1, cores=8, seconds=60)], [a, b])[1]
        self.assertEqual(d.machine, "b")
        self.assertEqual(d.finish, NOW + 60)
        self.assertEqual(self.decide([job(1, alone=True)], [a])[1].reason["kind"], "cores")
        del a.now["load_cores"]
        self.assertEqual(self.decide([job(1, cores=8, seconds=60)], [a])[1].stretch, 2)
        # A short wait on a quiet machine can beat starting stretched.
        d = self.decide([active(job(1, cores=8, seconds=50), machine="b"),
                         job(2, cores=8, seconds=60)], [a, b])[2]
        self.assertEqual((d.reason["machine"], d.reason["until"]), ("b", NOW + 20))

    def test_outside_load_is_not_charged_to_a_job(self):
        for change, kind in ((dict(free_gb=.5), "memory"),
                             (dict(disk_free_gb=8), "disk"), (dict(open=False, why="quiet"), "local-rule")):
            m = host()
            m.now.update(change)
            reason = self.decide([job(1)], [m])[1].reason
            self.assertEqual((reason["kind"], reason["holders"]), (kind, []))
            self.assertIn("until", reason)
        m = host(cards=[12])
        m.now["gpus"][0].update(used_gb=10, pool_gb=0)
        self.assertEqual(self.decide([job(2, gpu_gb=4)], [m])[2].reason["kind"], "gpu-memory")
        m.now["gpus"][0].update(used_gb=1, use=1)
        self.assertEqual(self.decide([job(2, gpu_gb=4)], [m])[2].reason["kind"], "gpu")
        m.heard = NOW - 46
        self.assertEqual(self.decide([job(3)], [m])[3].reason["kind"], "unreachable")

    def test_reserve_limits_total_promises_not_free_space(self):
        m = host(gb=12)
        m.facts.update(reserve_gb=2)
        m.now.update(free_gb=11)
        self.assertEqual(self.decide([job(1, gb=10)], [m])[1].machine, "a")
        m.now.update(free_gb=8)
        self.assertEqual(self.decide([job(1, gb=10)], [m])[1].reason["kind"], "memory")

    def test_use_the_runners_disk_threshold(self):
        m = host()
        m.now.update(disk_free_gb=6, disk_wanted_gb=12)
        self.assertEqual(self.decide([job(1)], [m])[1].machine, "a")
        m.now.update(disk_free_gb=12, disk_wanted_gb=30)
        self.assertEqual(self.decide([job(1)], [m])[1].reason["kind"], "disk")
        for coming, takes in ((10, "a"), (13, None)):        # a quarter of what is wanted stays free of what its jobs will still take
            m.now.update(disk_free_gb=20, disk_coming_gb=coming)
            self.assertEqual(self.decide([job(1)], [m])[1].machine, takes)

    def test_size_failure_not_masked_by_unrelated_machine(self):
        m = host("b")
        m.projects = ["elsewhere"]
        for machines in ([host(), m], [m, host()]):
            self.assertEqual(self.decide([job(1, cores=9)], machines)[1].reason["kind"], "none-fits")

    def test_only_one_machine_empties_and_small_jobs_backfill(self):
        machines = [host(), host("b")]
        jobs = [active(job(1, seconds=90)), active(job(2, seconds=100), machine="b"),
                job(3, alone=True, age=350), job(4, cores=6, seconds=200), job(5, cores=7, seconds=50)]
        d = self.decide(jobs, machines)
        self.assertEqual((d[3].reason["machine"], d[3].reason["until"]), ("a", NOW + 60))
        self.assertEqual(d[4].machine, "b")
        self.assertEqual(d[5].machine, "a")

    def test_idle_cards_absorb_small_jobs_but_stop_somewhere(self):
        m = host(cores=32, gb=128, cards=[48])
        running = [active(job(i, gpu_gb=1), card=0, gpu=.01) for i in range(15)]
        m.now["gpus"][0].update(used_gb=9, pool_gb=9, use=.09)
        # With credit for the use we see, a sixteenth fits. One more
        # waits even with plenty of memory and hardly any card activity.
        history = [History("p", "tiny", 30, "a", 1, 1, .01, 1)] * 20
        d = self.decide(running + [job(i, gpu_gb=1, name="tiny") for i in (15, 16)], [m], history)
        self.assertEqual(d[15].machine, "a")
        self.assertEqual(d[16].reason["kind"], "gpu")

    def test_aged_large_job_cannot_be_kept_out_by_repeatedly_overrunning_short_jobs(self):
        for alone in (True, False):
            jobs = [active(job(1, cores=4, seconds=10), elapsed=50),
                    job(2, cores=8, alone=alone, age=1800), job(3, cores=3, seconds=1)]
            d = self.decide(jobs)
            self.assertIsNone(d[3].machine)
            self.assertGreater(d[2].reason["until"], NOW)
            self.assertEqual(self.decide(jobs[1:])[2].machine, "a")

    def test_what_surely_ends_before_an_aged_job_s_turn_runs_meanwhile(self):
        history = [History("p", "known", 100, "a", 1, 1)]
        jobs = [active(job(1, cores=1, seconds=900), elapsed=300), job(2, alone=True, age=1800), job(3, seconds=500), job(4, seconds=590),
                job(5, seconds=None, name="known"), job(6, seconds=None)]
        d = self.decide(jobs, None, history)
        self.assertEqual([d[i].machine for i in (2, 3, 4, 5, 6)], [None, "a", None, "a", "a"])
        self.assertEqual(d[2].reason["until"], NOW + 600)

    def test_first_short_and_foreground(self):
        for a, b in ((job(1, age=5), job(2, seconds=30)), (job(1, seconds=30), job(2, first=True)),
                     (job(1, background=True, seconds=15), job(2))):
            self.assertEqual(self.decide([a, b], [host(cores=1)])[2].machine, "a")

    def test_background_work_keeps_its_memory_and_not_its_processors(self):
        run = active(job(1, cores=8, gb=8, seconds=900, background=True), cores=8, gb=8)
        d = self.decide([run, job(2, cores=8, gb=4), job(3, cores=2), job(4, background=True)])
        self.assertEqual((d[2].machine, d[3].machine, d[4].machine), ("a", None, None))
        self.assertEqual((d[3].reason["kind"], d[3].reason["holders"]), ("cores", [2]))
        self.assertEqual(self.decide([run, job(2, gb=9)])[2].reason["kind"], "memory")
        m = host()
        m.now["load_cores"] = .4
        self.assertAlmostEqual(self.decide([run, job(2, cores=8, gb=4)], [m])[2].stretch, 1.05)
        self.assertEqual(self.decide([run, job(2, alone=True)])[2].reason["kind"], "alone")

    def test_background_jobs_do_not_share_the_processors_that_each_of_them_waits_for(self):
        def second(cores, **use):
            return self.decide([active(job(1, cores=8, background=True), cores=cores, gb=1, **use), job(2, cores=4, background=True)])[2]
        self.assertEqual(second(.3).reason["kind"], "cores")                 # from a runner that doesn't say
        self.assertEqual(second(.3, short=.6).reason["kind"], "cores")       # it would use more if it could
        self.assertEqual(second(.3, short=.02).machine, "a")
        history = [History("p", "task1", 60, "a", 6, 1, exit=0)] * 3
        for short, there in ((.6, None), (.02, "a")):                       # one that somebody waits for
            run = active(job(1, cores=8), cores=1, gb=1, short=short)
            self.assertEqual(self.decide([run, job(2, cores=4)], history=history)[2].machine, there)

    def test_do_not_spend_the_only_place_for_another_job(self):
        a, b = host("a", gb=40), host("b")
        d = self.decide([job(1, cores=8), job(2, gb=24)], [a, b])
        self.assertEqual((d[1].machine, d[2].machine), ("b", "a"))
        a, b = host(cards=[24]), host("b")
        self.assertEqual(self.decide([job(3)], [a, b])[3].machine, "b")

    def test_a_job_past_its_guess_runs_on_as_the_longer_ones_did(self):
        def until(elapsed, lengths, limit=None, name="task1"):
            runs = [History("p", name, s, "a", 1, 1) for s in lengths]
            return self.decide([active(job(1, cores=8, seconds=limit), elapsed=elapsed), job(2, cores=8)], [host()], runs)[2].reason["until"] - NOW
        self.assertEqual(until(20, [30, 60, 90]), 40)
        self.assertEqual(until(65, [30, 60, 90, 600, 700]), 535)            # not what is left of the median, nor soon
        self.assertEqual(until(800, [30, 60, 90]), 800)                     # longer than all: as long again
        self.assertEqual(until(800, [30, 60, 90], limit=900), 100)
        self.assertEqual(until(200, [30, 900, 1000, 1100], name="other"), 800)      # its own were none so long: the project's

    def test_a_new_name_is_expected_to_take_what_the_project_s_jobs_take_and_not_its_limit(self):
        a, b = host(), host("b")
        a.now["load_cores"] = 4
        jobs = [active(job(1, cores=8, seconds=50), machine="b"), job(2, cores=8, seconds=7200)]
        self.assertEqual(self.decide(jobs, [a, b])[2].machine, None)            # half as long again of two hours is worse than 20 s
        runs = [History("p", "x", s, "a", 1, 1) for s in (10, 20, 60)]
        self.assertEqual(self.decide(jobs, [a, b], runs)[2].machine, "a")

    def test_a_new_name_is_expected_to_take_what_its_like_take(self):
        """On a card or not; and a run that failed at once says nothing of the next."""
        runs = [History("p", f"b{s}", s, "a", 1, 1) for s in (900, 1000, 1100)] + [
            History("p", f"g{s}", s, "a", 1, 1, asked_gpu_gb=2) for s in (90, 100, 110)]
        failed = History("p", "again", 1, "a", 1, 1, exit=1)
        for name, card, took in (("new", 0, 1000), ("new", 2, 100), ("again", 0, 1000), ("again", 2, 100)):
            d = self.decide([job(1, gpu_gb=card, seconds=7200, name=name)], [host(cards=[12])], runs + [failed] * (name == "again"))
            self.assertAlmostEqual(d[1].finish - NOW, took, delta=15)

    def test_of_several_at_once_the_last_ends_later_than_any_one_is_expected_to(self):
        runs = [History("p", "same", 100 * n, "a", 1, 1) for n in range(1, 9)]
        for n, until in ((1, 450), (2, 600), (4, 700), (8, 800)):
            jobs = [active(job(i, seconds=None, name="same"), elapsed=0) for i in range(n)] + [job(20, alone=True)]
            self.assertEqual(self.decide(jobs, [host(cores=16, gb=40)], runs)[20].reason["until"] - NOW, until)
        jobs[0].submission["needs"]["cores"] = 16       # what waits for one of them is told when that one ends
        self.assertEqual(self.decide([*jobs[:3], job(20, cores=16)], [host(cores=24, gb=40)], runs)[20].reason["until"] - NOW, 450)

    def test_a_job_for_which_a_machine_has_long_been_kept_free_waits_for_nothing_that_may_outlast_its_turn(self):
        history = [History("p", "known", 100, "a", 1, 1)]
        for head, there in ((None, "a"), (NOW - 900, "a"), (NOW - 3000, None)):
            jobs = [active(job(1, seconds=400), elapsed=100), job(2, alone=True, age=9000), job(3, seconds=600, name="known"), job(4, seconds=200)]
            jobs[1].head = head
            d = self.decide(jobs, None, history)
            self.assertEqual((d[3].machine, d[4].machine), (there, "a"))
            self.assertEqual([d[n].head for n in (2, 3, 4)], [True, False, False])
        jobs[1] = job(2, alone=True)         # nor does one that somebody put first, from the start
        jobs[1].turn = 1
        d = self.decide([*jobs, job(5, first=True, seconds=600, name="known")], None, history)
        self.assertEqual([d[n].machine for n in (2, 3, 4, 5)], [None, None, "a", None])

    def test_what_is_kept_is_what_the_runs_before_used(self):
        m = host(cores=16, gb=36)           # 32 for jobs
        jobs = [job(2, cores=8, gb=24, name="known"), job(3, cores=8, gb=24, name="known")]
        runs = [History("p", "known", 60, "a", 2, gb, asked_cores=8, asked_gb=24, exit=0) for gb in (3, 7, 4)]
        self.assertIsNone(self.decide(jobs, [m], runs)[3].machine)                  # its runner holds jobs to their limits alone
        m.facts["reserves"] = True
        d = self.decide(jobs, [m], runs)
        self.assertEqual((d[2].machine, d[3].machine, d[3].reserve_gb), ("a", "a", 9))
        self.assertIsNone(self.decide(jobs, [m], runs[1:])[3].machine)              # two runs say nothing yet
        failed = [dataclasses.replace(r, exit=1) for r in runs]
        self.assertIsNone(self.decide(jobs, [m], failed)[3].machine)
        jobs[1].full = True
        self.assertIsNone(self.decide(jobs, [m], runs)[3].machine)

    def test_a_new_name_s_claim_counts_as_the_project_s_claims_do(self):
        m = host(cores=16, gb=36)
        m.facts["reserves"] = True
        jobs = [job(2, cores=8, gb=24), job(3, cores=8, gb=24)]
        runs = [History("p", f"x{i}", 60, "a", 4, 1 + i / 4, asked_cores=4, asked_gb=20, exit=0) for i in range(20)]
        d = self.decide(jobs, [m], runs)
        self.assertEqual((d[2].machine, d[3].machine, round(d[3].reserve_gb, 2)), ("a", "a", round(24 * 5.5 / 20 * 1.1, 2)))

    def test_what_runs_counts_by_what_was_kept_or_by_more_that_it_uses(self):
        m = host(cores=16, gb=36)
        run = active(job(1, gb=30), gb=2, cores=1)
        run.reserve_gb = 5
        self.assertEqual(self.decide([run, job(2, gb=27)], [m])[2].machine, "a")
        run.use["gb"] = 10
        self.assertIsNone(self.decide([run, job(2, gb=27)], [m])[2].machine)

    def test_a_risky_job_shares_a_card_like_any_other(self):
        m = host(cards=[24])
        jobs = [job(1, gpu_gb=4, risky=True), job(2, gpu_gb=4), job(3, gpu_gb=4, risky=True)]
        for shares in (False, True):        # an older runner lets it have the card alone
            m.facts["gpu_reserves"] = shares
            self.assertEqual([self.decide(jobs, [m])[i].machine for i in (1, 2, 3)], ["a", "a" if shares else None, "a" if shares else None])

    def test_before_jobs_put_first_nothing_starts_that_together_could_outlast_their_turn(self):
        history = [History("p", "short", 100, "a", 1, 1)]
        short = dict(cores=2, name="short", seconds=300)
        runs = [active(job(n, cores=2, seconds=180), elapsed=30, cores=2) for n in (1, 2)]
        first, second = job(3, cores=6), job(4, alone=True)
        first.turn, second.turn = 1, 2
        d = self.decide([*runs, first, job(5, **short), job(6, **short)], [host()], history)
        self.assertEqual([d[n].machine for n in (3, 5, 6)], [None, "a", None])         # one has room beside it, two have not
        d = self.decide([*runs, first, second, job(5, **{**short, "seconds": 1200})], [host()], history)
        self.assertEqual([d[n].machine for n in (3, 4, 5)], [None] * 3)                # it could keep the second from its turn

    def test_who_only_takes_a_look_goes_first_one_of_a_session_at_a_time_and_not_before_whom_a_machine_is_kept_free_for(self):
        run = active(job(1, cores=6, seconds=3000), cores=6)
        old = [job(n, cores=2, seconds=3000, age=900 - n) for n in (2, 3)]
        looks = [job(4, cores=2, by="s"), job(5, cores=2, by="s"), job(6, cores=2, by="t")]
        long, big = job(7, cores=2, seconds=301, by="u"), job(8, cores=5, by="v")
        d = self.decide([run, *old, *looks, long, big], [host()])
        self.assertEqual([n for n in d if d[n].machine], [4])
        self.assertEqual(list(d), [4, 6, 2, 3, 5, 7, 8])
        self.assertEqual(list(self.decide([run, *old, active(looks[0]), *looks[1:]], [host()])), [6, 2, 3, 5])
        looks[0].state = "queued"
        old[1].stay, old[1].head = "a", NOW - 60
        self.assertEqual(list(self.decide([run, *old, *looks], [host()])), [3, 4, 6, 2, 5])
        looks[2].submitted = NOW - 601                      # it has waited: as behind one job after the other that has the machine alone
        self.assertEqual(list(self.decide([run, *old, *looks], [host()])), [6, 3, 4, 2, 5])
        old[1].head = NOW - 2700
        self.assertEqual(list(self.decide([run, *old, *looks], [host()])), [3, 6, 4, 2, 5])
        self.assertEqual(list(self.decide([job(9, by=["s"], age=1), job(10, by="s")], [host()])), [10, 9])

    def test_looks_without_end_keep_nobody_from_a_machine(self):
        for older in (dict(cores=8), dict(cores=8, alone=True)):
            jobs, ends, now, n = [job(1, seconds=3000, age=700, **older)], {}, NOW, 100
            jobs += [job(n + i, cores=8, seconds=300, by=str(i % 2), age=650) for i in range(60)]
            while not jobs[0].machine and now < NOW + 7200:
                for j in [j for j in jobs if ends.get(j.id, now + 1) <= now]:
                    jobs.remove(j)
                m = host()
                m.heard = now
                for d in plan(now, jobs, [m], ()):
                    j = next(j for j in jobs if j.id == d.job)
                    if d.head and j.head is None:
                        j.head = now
                    j.stay = (d.reason or {}).get("machine") if j.head is not None else None
                    if d.machine:
                        j.machine, j.state, j.began, ends[j.id] = d.machine, "running", now, now + 290
                now += 10
            self.assertLess(now, NOW + 3600)

    def test_a_job_stays_with_the_machine_that_is_kept_free_for_it(self):
        runs = [active(job(1, cores=8, seconds=400), elapsed=60, cores=8), active(job(2, cores=8, seconds=300), elapsed=60, machine="b", cores=8)]
        for stay, b_ends, there in ((None, 300, "b"), ("a", 300, "a"), ("gone", 300, "b"), ("a", 30, "b")):
            big = job(3, cores=8, age=900)
            big.stay = stay
            runs[0].submission["limit_s"] = 400 if b_ends == 300 else 2000
            runs[1].submission["limit_s"] = b_ends
            self.assertEqual(self.decide([*runs, big], [host(), host("b")])[3].reason["machine"], there)

    def test_background_work_holds_no_machine_that_could_go(self):
        m, fixed = host(), host("fixed")
        m.goes = True
        aside = job(1, background=True)
        d = self.decide([aside], [m])[1]
        self.assertEqual((d.machine, d.reason["kind"], d.reason["until"]), (None, "aside", NOW + 7200))
        self.assertEqual(self.decide([aside], [m, fixed])[1].machine, "fixed")
        self.assertEqual(self.decide([aside, job(2)], [m])[1].machine, "a")            # beside work that somebody waits for
        self.assertIsNone(self.decide([aside, active(job(2, background=True), cores=1)], [m])[1].machine)
        self.assertEqual(self.decide([job(1, background=True, age=7200)], [m])[1].machine, "a")

    def test_a_machine_with_a_card_takes_what_can_go_nowhere_else(self):
        plain, card = host("plain", gb=12), host("card", cards=[8])
        plain.now["free_gb"] = 2            # somebody's own work has the rest
        jobs = [active(job(2, gpu_gb=8), machine="card", card=0), job(3, gb=8), job(4, gpu_gb=8)]
        self.assertEqual(self.decide(jobs, [plain, card])[3].machine, "card")
        card.now["gpus"][0].update(used_gb=6)       # nor is a machine wanted whose card is somebody else's
        self.assertEqual(self.decide([active(job(1, cores=8), machine="plain"), job(3), job(4, gpu_gb=8)], [host("plain"), card])[3].machine, "card")

    def test_the_processors_beside_a_card_are_for_those_that_wait_for_it(self):
        plain, card = host("plain"), host("card", cores=16, cards=[8])
        busy = active(job(1, cores=8, seconds=600), machine="plain")
        on_card = active(job(2, gpu_gb=8), machine="card", card=0)
        self.assertEqual(self.decide([busy, on_card, job(3, cores=8)], [plain, card])[3].machine, "card")
        d = self.decide([busy, on_card, job(3, cores=8), job(4, gpu_gb=8), job(5, cores=2, on="card")], [plain, card])
        self.assertEqual((d[3].machine, d[3].reason["machine"], d[5].machine), (None, "plain", "card"))

    def test_an_exclusive_job_gets_its_turn_whatever_is_measured_beside_what_runs(self):
        m = host(cores=8, cards=[20])
        m.now.update(load_cores=1.5)
        m.now["gpus"][0].update(use=.3)
        run = active(job(1, cores=1, gpu_gb=2, seconds=100), card=0, gpu=.1)
        d = self.decide([run, job(2, alone=True, age=700), job(3, seconds=400)], [m])
        self.assertEqual((d[2].reason["kind"], d[2].reason["holders"]), ("alone", [1]))
        self.assertIsNone(d[3].machine)
        self.assertEqual(self.decide([job(2, alone=True)], [m])[2].reason["kind"], "cores")

    def test_no_machine_is_emptied_for_an_exclusive_job_that_somebody_s_work_there_keeps_from_starting(self):
        m = host(cores=32)
        m.facts["reserves"] = True
        run = active(job(1, cores=1, seconds=100))
        jobs = [job(2, alone=True, age=700), job(3, seconds=400)]
        for load, reason, other in ((12, "cores", "a"), (1.5, "alone", None)):
            m.now["load_cores"] = load
            d = self.decide([run, *jobs], [m])
            self.assertEqual((d[2].machine, d[2].reason["kind"], d[3].machine), (None, reason, other))
            self.assertEqual(self.decide(jobs, [m])[2].machine, None if load == 12 else "a")

    def test_of_a_card_s_memory_what_the_runs_before_used_is_kept_and_room_for_one_to_reach_its_claim(self):
        m = host(cores=16, gb=40, cards=[20])
        jobs = [job(i, gpu_gb=8, name="known") for i in (1, 2, 3, 4)]
        runs = [History("p", "known", 60, "a", 1, 1, .1, gb, asked_cores=1, asked_gb=1, asked_gpu_gb=8, exit=0) for gb in (1, 3, 2)]
        self.assertIsNone(self.decide(jobs, [m], runs)[3].machine)          # its runner holds jobs to their claims alone
        m.facts["gpu_reserves"] = True
        d = self.decide(jobs, [m], runs)
        self.assertEqual([(d[i].machine, d[i].reserve_gpu_gb) for i in (1, 2, 3)], [("a", 4)] * 3)         # 12 kept, and 4 more for any one
        self.assertEqual(d[4].machine, "a")
        self.assertEqual(self.decide([*jobs, job(5, gpu_gb=1)], [m], runs)[5].reason["kind"], "gpu-memory")
        jobs[1].full = True
        self.assertEqual(self.decide(jobs, [m], runs)[4].reason["kind"], "gpu-memory")

    def test_a_runner_that_runs_a_job_again_wants_less_of_a_card_kept_free(self):
        m = host(cards=[20])
        m.facts.update(gpu_reserves=True, gpu_room=.5)
        run = active(job(1, gpu_gb=12), card=0, gpu=.1, gpu_gb=1)
        run.reserve_gpu_gb = 3
        m.now["gpus"][0].update(used_gb=1, pool_gb=1)
        other = job(2, gpu_gb=12.5)
        self.assertEqual(self.decide([run, other], [m])[2].machine, "a")            # 3 kept, and half of the 9 that the first may still take
        other.submission["needs"]["gpu_gb"] = 13
        self.assertIsNone(self.decide([run, other], [m])[2].machine)
        other.submission["needs"]["gpu_gb"] = 9
        for one in (run, other):        # all of the 9 where one of the two could not run again
            self.assertEqual(self.decide([run, other], [m])[2].machine, "a")
            one.full = True
            self.assertIsNone(self.decide([run, other], [m])[2].machine)
            one.full = False
        run.again = False       # its grant is from before, and its supervisor knows nothing of it
        self.assertIsNone(self.decide([run, other], [m])[2].machine)

    def test_a_card_too_small_for_the_claim_is_not_taken_for_what_is_kept(self):
        m = host(cards=[12, 24])
        m.facts.update(gpu_reserves=True, gpu_room=.5)
        runs = [History("p", "known", 60, "a", 1, 1, .1, 1, asked_cores=1, asked_gb=1, asked_gpu_gb=20, exit=0) for _ in range(3)]
        d = self.decide([job(1, gpu_gb=20, name="known")], [m], runs)[1]
        self.assertEqual((d.machine, d.gpu), ("a", 1))

    def test_a_running_job_s_card_counts_by_what_was_kept_or_by_more_that_it_uses(self):
        m = host(cards=[20])
        m.facts["gpu_reserves"] = True
        run = active(job(1, gpu_gb=12), card=0, gpu=.1, gpu_gb=1)
        run.reserve_gpu_gb = 3
        m.now["gpus"][0].update(used_gb=1, pool_gb=1)
        self.assertEqual(self.decide([run, job(2, gpu_gb=8)], [m])[2].machine, "a")
        self.assertIsNone(self.decide([run, job(2, gpu_gb=9)], [m])[2].machine)         # the other may still take 9 more
        run.use["gpu_gb"] = 13          # beyond its claim, as it may be while it is alone there
        m.now["gpus"][0].update(used_gb=13, pool_gb=13)
        self.assertEqual(self.decide([run, job(2, gpu_gb=7)], [m])[2].machine, "a")
        self.assertIsNone(self.decide([run, job(2, gpu_gb=8)], [m])[2].machine)

    def test_a_new_name_s_claim_on_a_card_counts_as_the_project_s_do(self):
        m = host(cards=[20])
        m.facts["gpu_reserves"] = True
        runs = [History("p", f"x{i}", 60, "a", 1, 1, .1, i / 4, asked_cores=1, asked_gb=1, asked_gpu_gb=10, exit=0) for i in range(20)]
        self.assertAlmostEqual(self.decide([job(1, gpu_gb=8)], [m], runs)[1].reserve_gpu_gb, 8 * 2.375 / 10 * 1.1)

    def test_the_emptiest_of_those_that_go_runs_dry(self):
        fixed, busy, idle = host("fixed"), host("busy"), host("idle")
        busy.goes = idle.goes = True
        run = active(job(1, cores=2, seconds=900), machine="busy", cores=2)
        self.assertEqual(self.decide([run, job(2)], [idle, busy])[2].machine, "busy")
        self.assertEqual(self.decide([run, job(2)], [idle, busy, fixed])[2].machine, "fixed")

    def test_the_own_checkout_else_the_one_left_alone_longest(self):
        a = host()
        a.workspaces = [workspace() | dict(id=f"w{n}", job=n, worktree=tree) for n, tree in ((5, "x"), (3, "y"), (9, "z"), (4, "tree"), (6, "tree"))]
        self.assertEqual(self.decide([job(10)], [a])[10].workspace, "w6")
        a.workspaces = a.workspaces[:3]
        self.assertEqual(self.decide([job(10)], [a])[10].workspace, "w3")

    def test_wait_twenty_seconds_for_the_build_not_minutes(self):
        a, b = host(), host("b")
        a.workspaces = [workspace()]
        run = active(job(1, cores=8, seconds=50))
        d = self.decide([run, job(2, cores=8, seconds=250)], [a, b])[2]
        self.assertEqual((d.machine, d.reason["machine"], d.reason["until"]), (None, "a", NOW + 20))
        self.assertIn("b", {x["machine"] for x in d.alternatives})
        run.submission["limit_s"] = 900
        self.assertEqual(self.decide([run, job(2, cores=8, seconds=250)], [a, b])[2].machine, "b")

    def test_unknown_work_is_not_a_four_minute_build_by_default(self):
        a, b = host(), host("b")
        a.workspaces = [workspace()]
        d = self.decide([active(job(1, cores=8, seconds=110)), job(2, cores=2, seconds=None)], [a, b])[2]
        self.assertEqual(d.machine, "b")

    def test_duration_from_job_history_can_change_machine_and_backfill(self):
        history = [History("p", "task2", t, m, 3, 4) for m, t in (("a", 150), ("b", 40))]
        d = self.decide([job(2, cores=3)], [host(), host("b")], history)
        self.assertEqual(d[2].machine, "b")
        d = self.decide([active(job(1, seconds=100), machine="b"), job(3, alone=True, age=350),
                         job(2, cores=3, seconds=400)], [host("b")], history)
        self.assertEqual(d[2].machine, "b")

    def test_dependency_copy_and_missing_source(self):
        j = job(2)
        j.inputs = [dict(machine="b", job=1, path="f")]
        a, b = host(), host("b")
        self.assertEqual(self.decide([j], [a, b])[2].machine, "b")
        b.heard = None
        reason = self.decide([j], [a, b])[2].reason
        self.assertEqual((reason["kind"], reason["holders"]), ("input", [1]))

    def test_what_an_input_costs_to_bring_is_worth_some_waiting(self):
        def cloud(zone, network="n"):
            return dict(name="google", network=network, zone=zone)
        a, b = host(), host("b")
        a.facts["cloud"], b.facts["cloud"] = cloud("asia-east1-a"), cloud("us-west4-a")
        for gb, busy, expected in ((6, 300, None), (6, 1800, "a"), (.1, 300, "a"), (None, 300, "a")):
            j = job(2, cores=4, seconds=60)
            j.inputs = [dict(machine="b", job=1, path="f", gb=gb, **{"from": b.facts})]
            self.assertEqual(self.decide([active(job(1, cores=8, seconds=busy), machine="b"), j], [a, b])[2].machine, expected, (gb, busy))
        prices = [copy_price(dict(cloud=here), dict(cloud=there)) for here, there in (
            (None, cloud("us-west4-a")), (cloud("us-west4-a"), cloud("us-west4-a")), (cloud("us-west4-a"), cloud("us-west4-b")),
            (cloud("us-west4-a"), cloud("northamerica-northeast1-b")), (cloud("us-west4-a"), cloud("europe-west1-b")), (cloud("us-west4-a"), cloud("asia-east1-a")),
            (cloud("asia-east1-a"), cloud("asia-south1-b")), (cloud("us-west4-a"), cloud("us-west4-a", "other")), (cloud("us-west4-a"), None), (cloud("", ""), cloud("", "")))]
        self.assertEqual(prices, [0, 0, .01, .02, .05, .08, .08, .12, .12, .12])

    def test_workspace_is_not_granted_twice_or_while_reserved(self):
        m = host()
        m.workspaces = [workspace()]
        d = self.decide([job(1), job(2)], [m])
        self.assertEqual({d[1].workspace, d[2].workspace}, {"w", None})
        continuation = job(3, cores=8)
        continuation.machine, continuation.workspace = "a", "w"
        d = self.decide([active(job(1)), job(2), continuation], [m, host("b")])
        self.assertNotEqual(d[2].workspace, "w")
        self.assertEqual(d[3].reason["machine"], "a")
        m.workspaces = [workspace(busy=True)]
        run = active(job(42))
        run.workspace = "w"
        reason = self.decide([run, continuation], [m])[3].reason
        self.assertEqual((reason["kind"], reason["holders"]), ("workspace", [42]))

    def test_two_continuations_cannot_take_the_same_workspace(self):
        m = host()
        m.workspaces = [workspace()]
        jobs = [job(1), job(2)]
        for j in jobs:
            j.machine, j.workspace = "a", "w"
        d = self.decide(jobs, [m])
        self.assertEqual(d[1].machine, "a")
        self.assertEqual(d[2].reason["kind"], "workspace")
        self.assertEqual(d[2].reason["holders"], [1])

    def test_on_kind_and_size_even_if_a_machine_is_closed(self):
        a, b = host(), host("b")
        a.kind, b.kind, b.state = "small", "large", "draining"
        self.assertEqual(self.decide([job(1, on="small")], [a, b])[1].machine, "a")
        self.assertEqual(self.decide([job(2, on="large")], [a, b])[2].reason["kind"], "local-rule")
        self.assertEqual(self.decide([job(3, gb=50)], [a, b])[3].reason["kind"], "none-fits")

    def test_random_pools(self):
        r = random.Random(372)
        for _ in range(80):
            hosts = [host(str(n), r.randint(4, 16), r.randint(20, 64), [8, 16][:r.randint(0, 2)])
                     for n in range(6)]
            hosts[0].state, hosts[1].projects, hosts[2].now["open"] = "draining", ["other"], False
            hosts[3].heard = NOW - 80
            jobs = [job(n, r.randint(1, 8), r.randint(1, 16), r.choice([0, 0, 3, 8]),
                        seconds=r.randint(120, 600), alone=r.random() < .09, risky=r.random() < .15)
                    for n in range(35)]
            snapshot = copy.deepcopy((jobs, hosts))
            results = plan(NOW, jobs, hosts, [])
            self.assertEqual((jobs, hosts), snapshot)
            self.assertEqual(len(results), len(jobs))
            # On one calendar compare reservations before and after adding
            # later arrivals. Across hosts a new constraint can break a tie.
            pinned = [hosts[4]]
            earlier = plan(NOW, jobs[:15], pinned, [])
            self.assertEqual(earlier, plan(NOW, jobs, pinned, [])[:15])
            # Recompute from recorded starts/ends, independent of the planner's fit check.
            for i, d in enumerate(results):
                if d.machine is None:
                    self.assertTrue(d.reason["text"])
                    self.assertIn("until", d.reason)
                    if d.reason["until"]:
                        self.assertTrue(d.reason["holders"])
                        for h in d.reason["holders"]:
                            self.assertIn(h, range(i))
                            self.assertEqual(results[h].machine or results[h].reason["machine"], d.reason["machine"])
                else:
                    self.assertIn(d.machine, ("4", "5"))
            for m in hosts[4:]:
                events = []
                for d in results:
                    if d.finish and (d.machine or d.reason["machine"]) == m.name:
                        start = NOW if d.machine else d.reason["until"]
                        events.extend([(start, 1, d.job), (d.finish, -1, d.job)])
                running = {}
                for _, sign, n in sorted(events):
                    if sign < 0:
                        del running[n]
                        continue
                    running[n] = jobs[n].submission["needs"]
                    self.assertLessEqual(sum(q["gb"] for q in running.values()), m.facts["gb"] - 4)
                    self.assertLessEqual(sum(q["cores"] for q in running.values()), m.facts["cores"])
                    if any(q["alone"] for q in running.values()):
                        self.assertEqual(len(running), 1)
                    for card in m.facts["gpus"]:
                        occupants = [q for i, q in running.items() if results[i].gpu == card["index"]]
                        self.assertLessEqual(sum(q["gpu_gb"] for q in occupants), card["gb"])


if __name__ == "__main__":
    unittest.main()
