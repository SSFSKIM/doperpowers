"""The pool runner's promise at each boundary of the grant's life: real processes, killed there, one boundary per run.
However it falls, a command starts at most once, its end arrives when it had one, and nothing of it runs on."""

import concurrent.futures
import glob
import os
import time
import pathlib
import unittest

import pool_runner_standin as standin
from pool.runner import launch

PROGRAM = str(pathlib.Path(standin.__file__).resolve())
JOB = "echo $$ >> {counts}/{n}; sleep 300 & echo $! > {counts}/{n}.left; seq 1 200; sleep 0.3; echo last; exit 7"
WHOLE = "".join(f"{i}\n" for i in range(1, 201)) + "last\n"


class Killed(standin.Case):
    def setUp(self):
        super().setUp()
        self.first = 10 ** 6 + int.from_bytes(os.urandom(3), "big") * 1000     # so that what is in /tmp by the job's number is ours

    def boundaries(self, trial, at_once=6):
        """Runs `trial(n)`, which says whether anything was killed, for n = 1, 2, … until nothing is."""
        n, more = 1, True
        with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
            while more:
                done = list(pool.map(trial, range(n, n + at_once)))
                more, n = all(done), n + at_once
        return n - at_once + done.index(False)

    def place(self, n):
        base = self.base / str(n)
        base.mkdir()
        (base / "counts").mkdir()
        c = standin.Coordinator(base)
        self.addCleanup(c.server_close)
        self.addCleanup(c.shutdown)
        m = standin.Machine(c, base, systemd=self.systemd)
        self.addCleanup(m.end)
        return c, m, base / "counts"

    def starts(self, counts, n):
        return len((counts / str(n)).read_text().split()) if (counts / str(n)).exists() else 0

    def left(self, counts, n):
        at = counts / f"{n}.left"
        return at.exists() and at.read_text() and self.alive(int(at.read_text()))

    def gone(self, job):
        """The end is reported before the job's own path in /tmp goes, on a busy machine a moment before."""
        end = time.monotonic() + 10
        while (there := glob.glob(f"/tmp/dcp-{job}-*")) and time.monotonic() < end:
            time.sleep(.05)
        self.assertEqual(there, [])

    def test_the_runner_dies(self):
        def trial(n):
            c, m, counts = self.place(n)
            job = self.first + n
            commit = c.state({"file": "x"})
            m.start(PROGRAM, "runner", str(n))
            died = False
            try:
                c.until(lambda: c.reports or m.process.poll() is not None, "a report")
                if c.reports:
                    c.grant(job, JOB.format(counts=counts, n=n), commit)
                    c.until(lambda: m.process.poll() is not None or (a := c.attempts.get((job, 1))) and a["state"] == "ended" and c.whole(a),
                            "death or the end")
                if m.process.poll() is None:        # what follows the end has boundaries too
                    try:
                        m.process.wait(1)
                    except standin.subprocess.TimeoutExpired:
                        pass
                died = m.process.poll() is not None
                if died:
                    m.start()
                    if (job, 1) not in c.attempts and (job, 1) not in c.grants:
                        c.reports.clear()
                        c.grant(job, JOB.format(counts=counts, n=n), commit)
                a = c.over(job)
                self.assertEqual((a["state"], a["end"] and a["end"]["exit"], a["end"] and a["end"]["why"]), ("ended", 7, "exit"), (n, a))
                self.assertEqual(self.starts(counts, n), 1, n)
                self.assertEqual(c.log(job), WHOLE, n)
                self.assertFalse(self.left(counts, n), n)
                self.gone(job)
            except AssertionError as error:
                raise AssertionError(f"killed at boundary {n}: {error}\n{m.said()}") from None
            m.kill()
            return died
        self.assertGreater(self.boundaries(trial), 15)

    def test_the_supervisor_dies(self):
        ends = set()

        def trial(n):
            c, m, counts = self.place(n)
            job = self.first + n
            m.start(PROGRAM, "runner-of", str(n))
            c.grant(job, JOB.format(counts=counts, n=n), c.state({"file": "x"}))
            try:
                a = c.over(job, seconds=60)
                starts = self.starts(counts, n)
                whole = a["state"] == "ended" and a["end"]["why"] == "exit"
                ends.add(a["end"]["why"] if a["end"] else a["state"])
                if whole:
                    self.assertEqual((starts, a["end"]["exit"], c.log(job)), (1, 7, WHOLE), n)
                else:
                    self.assertEqual((a["state"], a["end"] and a["end"]["why"]) if starts else None, ("ended", "interrupted") if starts else None)
                    self.assertLessEqual(starts, 1, n)
                self.assertFalse(self.left(counts, n), n)
                self.gone(job)
                clean = (m.attempts / f"{job}-1/clean").exists()
            except AssertionError as error:
                raise AssertionError(f"killed at boundary {n}: {error}\n{m.said()}") from None
            m.kill()
            return not (whole and clean)
        self.assertGreater(self.boundaries(trial), 10)
        self.assertLessEqual({"interrupted", "exit"}, ends)


@unittest.skipUnless(launch.has_systemd(), "no systemd for this user here")
class KilledUnits(Killed):
    systemd = True


if __name__ == "__main__":
    unittest.main()
