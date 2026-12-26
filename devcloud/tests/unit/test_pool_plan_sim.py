"""Calibrate the replay against tiny traces with known answers."""

import sys
import unittest

import _path

sys.path.insert(0, str(_path.DEVCLOUD / "tests"))
from pool_sim import Task, machine, replay, stream


class Simulation(unittest.TestCase):
    def test_capacity_that_only_another_queue_could_use(self):
        # Two simultaneous jobs assigned to the same worker. FCFS leaves
        # the other one empty; one queue starts both and needs half the time.
        def run(policy):
            tasks = [Task(i, 0, 30, 3, 0, 4, 8, 0, alone=True) for i in (1, 3)]
            return replay(tasks, [machine(0), machine(1)], policy)

        local, pool = run("fcfs"), run("plan")
        self.assertEqual(sum(local.room), 30)
        self.assertEqual(sum(pool.room), 0)
        self.assertEqual(max(local.slow), 2)
        self.assertEqual(max(pool.slow), 1)
        self.assertEqual(max(local.wait), 30)

    def test_warm_counts_a_second_checkout_not_a_cold_start(self):
        tasks = [Task(i, 600 * i, 120, 8, 0, 8, 16, 0, tree=f"t{i}", build=True) for i in (0, 1)]
        result = replay(tasks, [machine(0)], "plan")
        self.assertEqual((result.warm, result.builds), (1, 2))
        self.assertEqual(result.slow, [3, 134 / 120])

    def test_ordinary_load_means_sixty_percent_of_the_bottleneck(self):
        from pool_sim import ordinary
        tasks = [Task(i, i * 10, 30, 1, .5, 1, 1, 1) for i in (1, 2)]
        ordinary(tasks, [machine(0, card=True)])
        self.assertAlmostEqual(tasks[1].at - tasks[0].at, 50)
        self.assertEqual(tasks[1].at, tasks[1].job.submitted)

    def test_outside_work_contends_but_is_not_itself_counted_as_useful_work(self):
        m = machine(0, outside=28)
        t = Task(0, 0, 30, 4, 0, 4, 8, 0)
        result = replay([t], [m], "plan")
        self.assertEqual(result.wait, [0])
        self.assertEqual(result.slow, [2])

    def test_exclusive_beside_a_stream_of_short_jobs(self):
        def run(policy):
            return replay(stream(), [machine(0)], policy)

        self.assertGreater(max(run("greedy").exclusive), 900)
        self.assertLess(max(run("plan").exclusive), 400)


if __name__ == "__main__":
    unittest.main()
