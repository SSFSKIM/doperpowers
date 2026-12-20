"""Marker accounting without a minute of wall time in CI."""
import json
from pathlib import Path
import tempfile
import types
import unittest

import pace


class Schedule(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.host = types.SimpleNamespace(root=Path(tmp.name), remote=False, endpoint="na")
        self.barriers = ["a"*32 + ":A/stream:local#" + str(i) for i in range(20, 30)]
        self.terminal = types.SimpleNamespace(engine="terminal", ordinal=2, spawned=False, turn=None,
                                              path=self.host.root / "row")

    def test_prearm_and_no_renumbering_or_reordering(self):
        for bs in (self.barriers[1:], self.barriers[::-1], [self.barriers[0]] * 10,
                   [b.replace("local", "signed-out") for b in self.barriers[:1]] + self.barriers[1:]):
            with self.assertRaises(ValueError):
                pace.Stream(self.host, self.terminal, bs)

    def test_unreached_barriers_have_no_success_and_no_double_counted_bytes(self):
        run = pace.Stream(self.host, self.terminal, self.barriers)
        run.start = 10
        with run.path.open("a") as f:
            for i in range(5360):
                when = run.start + i * 10000000
                print(when, "receive", i, file=f)
                print(when + 9, "wire", 44, file=f)
                if i != 1000:
                    print(when + 10, "snapshot", i, file=f)
        self.terminal.path.write_text(json.dumps({"message": {"content": [{"type": "text", "text":
            "".join("00000002%08d" % j for j in range(5360))}]}}))
        run.count = 5360
        results = run.collect()
        self.assertTrue(results["verified"])
        host = results["executors"]
        self.assertEqual([h["barrier"] for h in host], self.barriers)
        self.assertEqual(host[0]["result"], "unknown")
        self.assertEqual(host[1]["result"], "observed")
        self.assertEqual(sum(h["wireBytes"] for h in host), 5360 * 44)
        self.terminal.path.write_text('{"message":{"content":[{"text":"bad"}]}}')
        self.assertFalse(run.collect()["verified"])


if __name__ == "__main__":
    unittest.main()
