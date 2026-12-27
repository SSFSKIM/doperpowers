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
    def share(self, free, *jobs, new=None, part=None, background=()):
        """`jobs`: (kept, used, limit) each, all running, begun in this order; `free`: GB of the machine, 8 of them the system's reserve.
        Their limits then, and which of them is to end."""
        with tempfile.TemporaryDirectory() as folder:
            attempts = {}
            for i, (kept, used, limit) in enumerate(jobs):
                at = pathlib.Path(folder, str(i))
                at.mkdir()
                (at / "box.json").write_text(json.dumps({"group": str(at)}))
                (at / "began").write_text(json.dumps({"at": i}))
                (at / "memory.max").write_text(str(limit * procs.GB))
                (at / "memory.events").write_text("oom 0\noom_kill 0\n")
                attempts[str(i)] = Attempt(at=at, key=str(i), placed=True, state="running", reserve_gb=kept, use={"gb": used}, end=None,
                                           asked={"needs": {"gb": limit}, "background": i in background})
            with mock.patch.object(machine, "free_gb", lambda: free):
                runner = types.SimpleNamespace(attempts=attempts, facts={"reserve_gb": 8, "gb": 8 + (part or 99)}, part=part and {"gb": part},
                                               memory_lock=threading.Lock())
                for name in ("squeeze", "part_left"):
                    setattr(runner, name, types.MethodType(getattr(loop.Runner, name), runner))
                self.bound = loop.Runner.share_memory(runner, attempts[str(new)] if new is not None else None)
                loop.Runner.share_memory(runner)
            self.whys = [(a.at / "stop").read_text() if (a.at / "stop").exists() else "" for a in attempts.values()]
            return ([round(int((a.at / "memory.max").read_text()) / procs.GB, 1) for a in attempts.values()],
                    [i for i, a in enumerate(attempts.values()) if (a.at / "stop").exists()])

    def test_with_room_each_has_its_limit(self):
        self.assertEqual(self.share(100, (4, 1, 20), (4, 6, 30), (16, 7, 16)), ([20, 30, 16], []))

    def test_one_may_grow_into_what_is_free_whoever_it_is_kept_for(self):
        # 14 free, less 4 of the system: 5 more for each of the two that may go beyond what is kept for them, and a little beyond their use
        self.assertEqual(self.share(14, (4, 4, 20), (4, 6, 30)), ([9.2, 11.3], []))
        self.assertEqual(self.share(14, (4, 4, 20), (9, 1, 30)), ([9.2, 9], []))

    def test_what_a_job_has_not_used_yet_that_keeps_its_whole_limit_is_not_lent(self):
        self.assertEqual(self.share(14, (4, 4, 20), (4, 6, 30), (16, 10, 16)), ([6.2, 8.3, 16], []))

    def test_short_of_memory_the_latest_background_job_ends_else_the_latest_that_is_beyond_its_share(self):
        jobs = (4, 1, 20), (4, 6, 30), (4, 5, 30), (4, 1, 30), (16, 12, 16)
        self.assertEqual(self.share(7, *jobs, background=(0, 1))[1], [1])
        self.assertEqual(self.share(7, *jobs), ([20, 30, 30, 30, 16], [2]))       # nobody else's bound comes down on it meanwhile
        self.assertEqual(self.share(7, (4, 1, 20), (16, 16, 16), background=(1,))[1], [])     # nothing to gain, or all of it kept
        self.assertEqual(self.share(8, *jobs)[1], [])

    def test_beyond_its_claim_a_job_goes_while_there_is_memory_and_ends_first_when_there_is_none(self):
        self.assertEqual(self.share(54, (10, 9, 10), (10, 1, 10)), ([30, 10], []))      # three times its claim at most
        self.assertEqual(self.share(24, (10, 9, 10), (4, 3, 20))[0], [11, 20])        # what one within its claim may need comes first
        self.assertEqual(self.share(7, (4, 1, 20), (10, 12, 10), (4, 6, 30), background=(0,))[1], [1])
        self.assertEqual(self.whys[1], "memory")

    def test_a_new_one_gets_what_is_kept_for_it_and_its_part(self):
        self.share(20, (4, 6, 30), (6, 0, 40), new=1)
        self.assertAlmostEqual(self.bound, 6 + (20 - 4 - 6) / 2, 1)

    def test_of_a_part_of_a_machine_no_more_than_the_part_is_given(self):
        self.assertEqual(self.share(100, (2, 1, 30), (2, 0, 30), part=8)[0], [4.5, 3.5])
        self.assertEqual(self.share(100, (2, 1, 30), (2, 8, 30), part=8)[1], [1])

    def test_a_job_that_has_run_for_a_while_keeps_what_it_seems_to_need(self):
        with tempfile.TemporaryDirectory() as folder:
            at = pathlib.Path(folder, "3-1")
            at.mkdir()
            sub = {"needs": {"gb": 30}, "background": True}
            (at / "grant.json").write_text(json.dumps({"submission": sub, "reserve_gb": 8}))
            a = loop.Attempt(at)
            a.state = "running"
            (at / "use.json").write_text(json.dumps({"cores": 1, "gb": .2, "peak_gb": 1}))
            for ago, background, peak, kept in ((400, False, 1, 8), (60, True, 1, 8), (600, True, 1.001, 2.01), (600, True, 20, 2.01)):     # settled once
                (at / "began").write_text(json.dumps({"at": time.time() - ago}))
                (at / "use.json").write_text(json.dumps({"cores": 1, "gb": .2, "peak_gb": peak}))
                sub["background"] = a.grant["submission"]["background"] = background
                self.assertEqual((a.reserve_gb, a.entry(False)["use"]["kept_gb"]), (kept, kept))
            self.assertEqual(loop.Attempt(at).settled, 2.01)
            (at / "settled.json").unlink()
            sub["background"] = False
            (at / "use.json").write_text(json.dumps({"cores": 1, "gb": .2, "peak_gb": 1.5}))
            (at / "grant.json").write_text(json.dumps({"submission": sub, "reserve_gb": 8}))
            a = loop.Attempt(at)
            a.state = "running"
            self.assertEqual(a.reserve_gb, 5, "more room for one that somebody waits for")
            for whole in (None, 30):            # not to be started twice, or on a machine that cannot move limits
                (at / "grant.json").write_text(json.dumps({"submission": sub, "reserve_gb": whole}))
                (at / "settled.json").unlink(missing_ok=True)
                a = loop.Attempt(at)
                a.state = "running"
                self.assertEqual(a.reserve_gb, 30)


if __name__ == "__main__":
    unittest.main()
