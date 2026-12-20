"""Marker accounting without a minute of wall time in CI."""
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest import mock

import pace


class Schedule(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.host = types.SimpleNamespace(root=Path(tmp.name), remote=False, endpoint="na",
                                          reader=lambda engine: {"reader": "sub", "connection": None})
        self.barriers = ["a"*32 + ":A/stream:local#" + str(i) for i in range(20, 30)]
        self.terminal = types.SimpleNamespace(engine="terminal", ordinal=2, spawned=False, turn=None,
                                              path=self.host.root / "row")

    def test_bind_reader_at_arm_not_first_emit(self):
        run = pace.Stream(self.host, self.terminal, self.barriers)
        self.addCleanup(run.close)
        self.host.reader = lambda engine: {}
        selector = json.loads(run.arm.read_bytes())
        self.assertEqual((selector["reader"], selector["connection"]), ("sub", None))

    def test_failed_thread_start_does_not_block_cleanup(self):
        run = pace.Stream(self.host, self.terminal, self.barriers)
        with mock.patch.object(run.thread, "start", side_effect=RuntimeError("no threads")):
            with self.assertRaisesRegex(RuntimeError, "no threads"):
                run.emit()
        run.close()
        self.assertFalse(run.arm.exists())

    def test_cancel_stalled_arm_before_retiring_selector(self):
        entered, cancelled = threading.Event(), threading.Event()
        observed = []

        def stalled_arm(_):
            entered.set()
            # Two sequential bridge exchanges can outlast a 12s timed join.
            for _ in range(2):
                if cancelled.wait(6.5):
                    break
            observed.append(run.arm.exists())

        self.terminal.arm, self.terminal.cancel = stalled_arm, cancelled.set
        run = pace.Stream(self.host, self.terminal, self.barriers)
        run.emit()
        try:
            self.assertTrue(entered.wait(2))
            run.close()
            self.assertFalse(run.thread.is_alive())
            self.assertTrue(cancelled.is_set())
            self.assertEqual(observed, [True])
            self.assertFalse(run.arm.exists())
        finally:
            cancelled.set()
            run.thread.join()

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
        self.assertEqual(results["reader"], "sub")
        host = results["executors"]
        self.assertEqual([h["barrier"] for h in host], self.barriers)
        self.assertEqual(host[0]["result"], "unknown")
        self.assertEqual(host[1]["result"], "observed")
        self.assertEqual(sum(h["wireBytes"] for h in host), 5360 * 44)
        self.terminal.path.write_text('{"message":{"content":[{"text":"bad"}]}}')
        self.assertFalse(run.collect()["verified"])


if __name__ == "__main__":
    unittest.main()
