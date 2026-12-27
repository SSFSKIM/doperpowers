"""What each job may grow by where the limits add up to more than the machine has."""

import json
import pathlib
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import _path  # noqa: F401
from pool.runner import loop, machine, procs


class Attempt(types.SimpleNamespace):
    __hash__ = object.__hash__


class Share(unittest.TestCase):
    def caps(self, free, *jobs, new=None, part=None):
        """`jobs`: (kept, used, limit) each, all running; `free`: GB of the machine, 4 of them half the system's reserve."""
        with tempfile.TemporaryDirectory() as folder:
            attempts = {}
            for i, (kept, used, limit) in enumerate(jobs):
                at = pathlib.Path(folder, str(i))
                at.mkdir()
                (at / "box.json").write_text(json.dumps({"group": str(at)}))
                (at / "memory.max").write_text(str(limit * procs.GB))
                (at / "memory.events").write_text("oom 0\noom_kill 0\n")
                attempts[str(i)] = Attempt(at=at, placed=True, state="running", reserve_gb=kept, use={"gb": used}, asked={"needs": {"gb": limit}})
            with mock.patch.object(machine, "free_gb", lambda: free):
                runner = types.SimpleNamespace(attempts=attempts, facts={"reserve_gb": 8, "gb": 8 + (part or 99)}, part=part and {"gb": part}, memory_lock=threading.Lock())
                bound = loop.Runner.share_memory(runner, attempts[str(new)] if new is not None else None)
            if new is not None:
                self.assertAlmostEqual(bound, new and jobs[new][0], 1)
            return [round(int((a.at / "memory.max").read_text()) / procs.GB, 1) for a in attempts.values()]

    def test_with_room_each_has_its_limit(self):
        self.assertEqual(self.caps(100, (4, 1, 20), (4, 6, 30), (16, 10, 16)), [20, 30, 16])

    def test_what_is_kept_for_others_is_not_given_away(self):
        # 14 free, less 4 of the system, less the 6 the third has not used yet: 4 for the two that may go beyond
        self.assertEqual(self.caps(14, (4, 4, 20), (4, 6, 30), (16, 10, 16)), [6, 8, 16])

    def test_of_a_part_of_a_machine_no_more_than_the_part_is_given(self):
        self.assertEqual(self.caps(100, (4, 1, 8), (4, 0, 8), part=8), [4, 4])
        self.assertEqual(self.caps(100, (4, 6, 20), (4, 0, 8), part=14), [8, 6])

    def test_with_nothing_free_only_the_one_beyond_its_share_is_held(self):
        self.assertEqual(self.caps(3, (4, 1, 20), (4, 6, 30)), [4, 6])

    def test_a_background_job_that_has_run_for_a_while_keeps_what_it_seems_to_need(self):
        with tempfile.TemporaryDirectory() as folder:
            at = pathlib.Path(folder, "3-1")
            at.mkdir()
            sub = {"needs": {"gb": 30}, "background": True}
            (at / "grant.json").write_text(json.dumps({"submission": sub, "reserve_gb": 8}))
            a = loop.Attempt(at)
            a.state = "running"
            (at / "use.json").write_text(json.dumps({"cores": 1, "gb": .2, "peak_gb": 1}))
            for ago, background, peak, kept in ((600, False, 1, 8), (60, True, 1, 8), (600, True, 1.001, 2.01), (600, True, 20, 2.01)):     # settled once
                (at / "began").write_text(json.dumps({"at": time.time() - ago}))
                (at / "use.json").write_text(json.dumps({"cores": 1, "gb": .2, "peak_gb": peak}))
                sub["background"] = a.grant["submission"]["background"] = background
                self.assertEqual((a.reserve_gb, a.entry(False)["use"]["kept_gb"]), (kept, kept))
            self.assertEqual(loop.Attempt(at).settled, 2.01)
            for whole in (None, 30):            # not to be started twice, or on a machine that cannot move limits
                (at / "grant.json").write_text(json.dumps({"submission": sub, "reserve_gb": whole}))
                (at / "settled.json").unlink(missing_ok=True)
                a = loop.Attempt(at)
                a.state = "running"
                self.assertEqual(a.reserve_gb, 30)

    def test_a_new_job_starts_under_what_is_kept_for_it_and_the_others_give_back_first(self):
        # 20 free, less 4, less the 16 kept for the new one: nothing is left to lend
        self.assertEqual(self.caps(20, (4, 6, 30), (16, 0, 40), new=1)[0], 6)


if __name__ == "__main__":
    unittest.main()
