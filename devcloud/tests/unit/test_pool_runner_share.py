"""What each job may grow by where the limits add up to more than the machine has."""

import json
import pathlib
import tempfile
import types
import unittest
from unittest import mock

import _path  # noqa: F401
from pool.runner import loop, machine, procs


class Share(unittest.TestCase):
    def caps(self, free, *jobs):
        """`jobs`: (kept, used, limit) each, all running; `free`: GB of the machine, 4 of them half the system's reserve."""
        with tempfile.TemporaryDirectory() as folder:
            attempts = {}
            for i, (kept, used, limit) in enumerate(jobs):
                at = pathlib.Path(folder, str(i))
                at.mkdir()
                (at / "box.json").write_text(json.dumps({"group": str(at)}))
                (at / "memory.max").write_text(str(limit * procs.GB))
                (at / "memory.current").write_text(str(int(used * procs.GB)))
                attempts[str(i)] = types.SimpleNamespace(at=at, placed=True, state="running", reserve_gb=kept, use={"gb": used}, asked={"needs": {"gb": limit}})
            with mock.patch.object(machine, "free_gb", lambda: free):
                loop.Runner.share_memory(types.SimpleNamespace(attempts=attempts, facts={"reserve_gb": 8}))
            return [round(int((a.at / "memory.max").read_text()) / procs.GB, 1) for a in attempts.values()]

    def test_with_room_each_has_its_limit(self):
        self.assertEqual(self.caps(100, (4, 1, 20), (4, 6, 30), (16, 10, 16)), [20, 30, 16])

    def test_what_is_kept_for_others_is_not_given_away(self):
        # 14 free, less 4 of the system, less the 6 the third has not used yet: 4 for the two that may go beyond
        self.assertEqual(self.caps(14, (4, 4, 20), (4, 6, 30), (16, 10, 16)), [6.2, 8.2, 16])

    def test_with_nothing_free_only_the_one_beyond_its_share_is_held(self):
        self.assertEqual(self.caps(3, (4, 1, 20), (4, 6, 30)), [4, 6.2])


if __name__ == "__main__":
    unittest.main()
