"""`devcloud run` and `logs` (pool/client/run.py) against the stand-in coordinator: one job whatever happens to the
connection, the whole output once, the command's status, and what a signal leaves behind."""

import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

import _path
from pool_standin import ClientBase, git
from pool.client import common, run


class RunTest(ClientBase):
    def test_a_job_from_start_to_end(self):
        def play(job):
            time.sleep(0.05)
            self.pool.change(412, reason=None, state="granted", machine="blue", granted=job["submitted"] + 3)
            time.sleep(0.05)
            self.pool.change(412, state="running", began=job["submitted"] + 14, workspace={"id": "w1", "fresh": False, "from": 398, "copied_gb": 2.7})
            self.pool.change(412, log=b"one\n")
            time.sleep(0.05)
            self.pool.change(412, log=b"two\n")
            self.pool.finish(412, exit=3, ended=job["submitted"] + 144, cpu_s=676, peak_gb=9.1)
        self.pool.play = play
        code, out, err = self.client("run", "--cores", "8", "--gb", "16", "--limit", "1h30m", "--name", "suite", "--after",
                                     "7:build/bin/", "--after", "8", "--out", "./report", "--env", "A=b c", "--", "make && make test")
        self.assertEqual((code, out), (3, "one\ntwo\n"), err)
        lines = err.splitlines()
        self.assertEqual(lines[0], "job 412 waits: blue's cores are held by job 398")
        self.assertEqual(lines[1], "job 412 goes to blue")
        self.assertEqual(lines[2], "job 412 on blue: exit 3; used 5.2 of 8 cores, 9.1 of 16 GB; waited 3s, prepared the "
                                   "checkout job 398 used, its ignored files (a build tree) kept, 2.7 GB copied from other machines, in 11s, ran 2m10s")
        self.assertEqual(len(lines), 3)
        asked = self.job()["submission"]
        self.assertRegex(asked.pop("key"), "^[0-9a-f]{32}$")
        head = git(self.work, "rev-parse", "HEAD").decode().strip()
        self.assertEqual(asked, {
            "project": "someone/thing", "worktree": "work", "commit": head, "base": head, "dirty": False,
            "command": "make && make test", "cwd": "", "name": "suite", "by": "0123abcd",
            "needs": {"cores": 8, "gb": 16, "gpu": False, "gpu_gb": None, "alone": False, "risky": False, "os": "linux"},
            "limit_s": 5400, "background": False, "once": False, "on": None,
            "after": [{"job": 7, "path": "build/bin"}, {"job": 8, "path": None}], "in": None, "out": ["report"],
            "env": {"A": "b c"}})
        self.assertEqual(self.pool.connections, 1)

    def test_a_job_that_kept_a_card_idle_is_told(self):
        for off, told in ((600, True), (200, False), (100, False)):
            job = {"id": 5, "state": "finished", "needs": {"gpu": True, "gpu_gb": 4}, "end": {"exit": 0, "why": "exit", "began": 1000, "ended": 2000, "gpu_off_s": off}}
            self.assertEqual("nothing of it was on the card for 10m" in run.account(job), told, off)
        for short in (True, False):
            job["end"].update(exit=1, gpu_short=short)
            self.assertEqual("others on the card left it less" in run.account(job), short)

    def test_words_are_quoted_and_the_session_is_named(self):
        (self.tmp / "sminos").mkdir()
        (self.tmp / "sminos/0123abcd-0000-4000-8000-000000000000.json").write_text('{"alias": "builder"}')
        self.pool.run_all()
        self.client("run", "--", "echo", "a b", "--gpu")
        asked = self.job()["submission"]
        self.assertEqual((asked["command"], asked["by"]), ("echo 'a b' --gpu", "builder#0123abcd"))

    def test_figures_nobody_gave_are_null(self):
        self.client("run", "--detach", "--gpu-gb", "9.5", "--", "x")
        self.assertEqual(self.job()["submission"]["needs"], {"cores": None, "gb": None, "gpu": True, "gpu_gb": 9.5, "alone": False,
                                                             "risky": False, "os": "linux"})

    def test_risky_asks_for_a_gpu(self):
        self.client("run", "--detach", "--risky", "--", "x")
        needs = self.job()["submission"]["needs"]
        self.assertEqual((needs["risky"], needs["gpu"], needs["gpu_gb"]), (True, True, None))

    def test_detach_prints_the_number_alone(self):
        code, out, err = self.client("run", "--detach", "--", "x")
        self.assertEqual((code, out, err), (0, "412\n", "job 412 waits: blue's cores are held by job 398\n"))
        self.pool.answer_id_alone = True
        self.assertEqual(self.client("run", "--detach", "--", "x")[1:], ("413\n", "job 413 waits: blue's cores are held by job 398\n"))
        self.assertEqual(json.loads(self.client("run", "--detach", "--json", "--", "x")[1])["id"], 414)

    def test_another_jobs_tree_sends_no_source(self):
        self.pool.run_all()
        (self.work / "main.c").write_text("edited\n")
        code, _, err = self.client("run", "--in", "398", "--", "x")
        self.assertEqual(code, 0)
        self.assertIn("in the tree of job 398 as that job left it: edits made here since are not in it", err)
        self.assertEqual((self.job()["submission"]["in"], self.job()["submission"]["commit"], self.pool.packs), (398, None, [b""]))

    # --- a connection that goes ---

    def quick(self):
        for name, value in (("SUBMIT_S", 1), ("FOLLOW_S", 1)):
            patch = mock.patch.object(run, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_an_answer_lost_makes_no_second_job(self):
        self.pool.run_all()
        self.pool.cut_after["POST", "/v1/jobs"] = 1
        code, out, err = self.client("run", "--", "x")
        self.assertEqual((code, out, list(self.pool.jobs)), (0, "hello\n", [412]), err)
        self.assertIn("repeating it", err)

    def test_no_answer_at_all_leaves_the_same_submission_for_later(self):
        self.quick()
        (self.work / "main.c").write_text("as submitted\n")
        self.pool.cut_after["POST", "/v1/jobs"] = 1
        self.pool.cut["POST", "/v1/jobs"] = 0
        with mock.patch.object(run.time, "sleep", side_effect=lambda s: self.pool.cut.update({("POST", "/v1/jobs"): 99})):
            code, out, err = self.client("run", "--detach", "--", "x")
        self.assertEqual((code, out), (241, ""))
        self.assertIn("whether the job exists is not known", err)
        again = re.search(r"devcloud (run --key [0-9a-f]{32})$", err.strip()).group(1).split()
        self.pool.cut.clear()
        (self.work / "main.c").write_text("edited since\n")
        code, out, _ = self.client(*again, "--detach")
        self.assertEqual((code, out, list(self.pool.jobs)), (0, "412\n", [412]))
        # Taken up, it is no longer kept; the key then belongs to that job alone.
        self.assertEqual(self.client(*again)[0], 240)
        code, _, err = self.client(*again, "--", "x")
        self.assertEqual(code, 240)
        self.assertIn("belongs to job 412", err)

    def test_a_submission_that_never_arrived_goes_later_as_it_was(self):
        self.quick()
        (self.work / "main.c").write_text("as submitted\n")
        self.pool.cut["POST", "/v1/jobs"] = 99
        with mock.patch.object(run.time, "sleep"):
            _, _, err = self.client("run", "--detach", "--", "x")
        self.pool.cut.clear()
        (self.work / "main.c").write_text("edited since\n")
        self.assertEqual(self.client("run", "--detach", "--key", err.strip()[-32:])[1], "412\n")
        self.assertEqual(git(self.pool.repo("someone/thing"), "show", self.job()["submission"]["commit"] + ":main.c"),
                         b"as submitted\n")

    def unanswered(self, *more):
        """A submission of an edit that no answer came for: the words that take it up."""
        self.quick()
        (self.work / "main.c").write_text("as submitted\n")
        self.pool.cut["POST", "/v1/jobs"] = 99
        with mock.patch.object(run.time, "sleep"):
            _, _, err = self.client("run", "--detach", *more, "--", "x")
        self.pool.cut.clear()
        return err

    def test_what_waits_to_be_sent_again_outlives_the_store(self):
        with mock.patch("pool.client.snapshot.KEEP_S", -1):         # old at once
            again = self.unanswered().strip()[-32:]
            [store] = [path.parent for path in (self.tmp / "cache/devcloud/pool").glob("*/objects")]
            (self.work / "main.c").write_text("edited since\n")
            self.assertEqual(self.client("run", "--detach", "--", "y")[1], "412\n")     # another run cleans up too
            self.assertTrue((store / "objects").exists())
            self.assertEqual(self.client("run", "--detach", "--key", again)[1], "413\n")
            self.assertFalse((store / "objects").exists())          # sent, it holds nothing any more
        self.assertEqual(git(self.pool.repo("someone/thing"), "show", self.job()["submission"]["commit"] + ":main.c"),
                         b"as submitted\n")

    def test_what_nobody_sent_again_goes_in_the_end(self):
        again = self.unanswered().strip()[-32:]
        os.utime(common.pending(again), (0, 0))
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.tmp / "cache")}), \
                mock.patch("pool.client.snapshot.KEEP_S", -1):
            self.client("run", "--detach", "--", "y")
        self.assertFalse(common.pending(again).exists())

    def test_what_waits_is_sent_though_its_worktree_is_gone(self):
        side = self.tmp / "side"
        git(self.work, "worktree", "add", "-q", "-b", "side", str(side))
        first, self.work = self.work, side
        again = self.unanswered().strip()[-32:]
        self.work = first
        git(self.work, "worktree", "remove", "--force", str(side))
        code, out, err = self.client("run", "--detach", "--key", again)
        self.assertEqual((code, out), (0, "412\n"), err)
        self.assertEqual(git(self.pool.repo("someone/thing"), "show", self.job()["submission"]["commit"] + ":main.c"),
                         b"as submitted\n")

    def test_a_disk_that_is_full_after_the_yes_hides_no_job(self):
        full = OSError(28, "No space left on device")
        for name in ("pool.client.snapshot.Store.remember", "pathlib.Path.unlink", "os.utime"):
            real = {"pathlib.Path.unlink": pathlib.Path.unlink, "os.utime": os.utime}.get(name)

            def fails(path, *args, **kwargs):
                if self.pool.jobs and (real is None or isinstance(path, int) or "pending" in str(path)):
                    raise full
                return real(path, *args, **kwargs) if real else None
            self.pool.jobs.clear()
            with mock.patch(name, autospec=True, side_effect=fails):
                code, out, err = self.client("run", "--detach", "--", "x")
            self.assertEqual((code, out), (0, "412\n"), (name, err))

    def test_a_submission_that_cant_be_kept_still_says_its_key(self):
        real = pathlib.Path.mkdir

        def fails(path, *args, **kwargs):
            if path.name == "pending":
                raise OSError(28, "No space left on device")
            return real(path, *args, **kwargs)
        with mock.patch("pathlib.Path.mkdir", autospec=True, side_effect=fails):
            err = self.unanswered()
        self.assertRegex(err, r"No space left on device\)\. To learn it, run the same command with --key [0-9a-f]{32}$")

    def test_a_long_output_after_the_end_comes_whole(self):
        # A clock that runs a second a look, and a sleep that takes its time from it: only a standstill may end it.
        text = b"".join(b"line %d\n" % n for n in range(4000))
        self.pool.run_all(log=text)
        self.client("run", "--detach", "--", "x")
        self.until(lambda: self.pool.jobs[412]["state"] == "finished")
        self.pool.cap = 500
        clock = [0.0]

        def tick(seconds=0.01):
            clock[0] += seconds
            return clock[0]
        with mock.patch.object(run.time, "monotonic", side_effect=tick), mock.patch.object(run.time, "sleep", side_effect=tick):
            code, out, err = self.client("logs", "-f", "412")
        self.assertEqual((code, len(out)), (0, len(text)), err)
        self.assertNotIn("have not arrived", err)
        self.pool.change(412, end={**self.pool.jobs[412]["end"], "log_bytes": len(text) + 1})
        with mock.patch.object(run.time, "monotonic", side_effect=tick), mock.patch.object(run.time, "sleep", side_effect=tick):
            code, out, err = self.client("logs", "-f", "412")
        self.assertEqual((code, len(out)), (0, len(text)))
        self.assertIn("the last bytes of the output have not arrived", err)

    def test_a_machine_that_falls_silent_while_the_output_is_followed(self):
        def play(job):
            self.pool.change(412, state="granted", machine="blue", granted=time.time())
            for state in ("unknown", "running"):
                time.sleep(0.1)
                self.pool.change(412, state=state)
            time.sleep(0.1)
            self.pool.finish(412)
        self.pool.play = play
        err = self.client("run", "--", "x")[2].splitlines()
        self.assertIn("job 412 is on blue, which has not been heard from; what it did is known when blue is back", err)
        self.assertLess(err.index("job 412 goes to blue"), len(err) - 2)
        self.assertEqual(err[-2], "job 412 runs on blue")

    def test_the_output_is_whole_and_once_over_a_bad_connection(self):
        text = b"".join(b"line %d\n" % n for n in range(3000))

        def play(job):
            self.pool.change(412, state="running", machine="blue", granted=time.time(), began=time.time())
            for at in range(0, len(text), 4000):
                self.pool.change(412, log=text[at:at + 4000])
                time.sleep(0.01)
            self.pool.finish(412)
        self.pool.play, self.pool.cap = play, 3000
        self.pool.cut_after["GET", "/log"] = 3
        with mock.patch.object(run.time, "sleep", side_effect=lambda s, sleep=time.sleep: sleep(min(s, 0.02))):
            code, out, err = self.client("run", "--", "x")
        self.assertEqual((code, out == text.decode()), (0, True), err)

    def test_a_coordinator_that_stays_away(self):
        self.quick()
        self.pool.play = lambda job: self.pool.change(412, log=b"abc", state="running", machine="blue")
        self.client("run", "--detach", "--", "x")
        time.sleep(0.05)
        self.pool.cut["GET", "/log"] = 0
        with mock.patch.object(run.time, "sleep"):
            follow = mock.patch.object(run.Follow, "once", autospec=True, side_effect=self.once_then_nothing)
            with follow:
                code, out, err = self.client("logs", "-f", "412")
        self.assertEqual((code, out), (241, "abc"))
        self.assertIn("devcloud logs -f --from 3 412", err)

    def once_then_nothing(self, stream, wait, once=run.Follow.once):
        self.pool.cut["GET", "/log"] = 99 if stream.at else 0
        return once(stream, wait)

    def test_output_that_trails_the_end(self):
        def play(job):
            self.pool.change(412, state="running", machine="blue", began=time.time(), granted=time.time(), log=b"a")
            self.pool.finish(412, log_bytes=2)
            time.sleep(0.3)
            self.pool.change(412, log=b"b")
        self.pool.play = play
        with mock.patch.object(run.time, "sleep", side_effect=lambda s, sleep=time.sleep: sleep(min(s, 0.05))):
            self.assertEqual(self.client("run", "--", "x")[:2], (0, "ab"))

    # --- the end ---

    def ending(self, **fields):
        job = {"id": 5, "state": "finished", "machine": "blue", "needs": {"cores": 8, "gb": 16}, "asked": {}, "limit_s": 60,
               "end": {"exit": 0, "why": "exit"}, **fields}
        return run.status(job), run.account(job)

    def test_every_kind_of_end(self):
        for end, code, words in (
                ({"exit": 0, "why": "exit"}, 0, "exit 0"),
                ({"exit": None, "signal": 11, "why": "exit"}, 139, "killed by signal 11"),
                ({"exit": None, "signal": 9, "why": "memory"}, 242, "more than its 16 GB; run it again with --gb 24"),
                ({"exit": None, "signal": 15, "why": "limit"}, 242, "limit of 1m; run it again with a longer --limit"),
                ({"exit": 1, "why": "gpu-fault"}, 242, "its own work caused"),
                ({"exit": None, "why": "interrupted"}, 242, "restarted"),
                ({"exit": None, "why": "cancelled"}, 242, "cancelled")):
            self.assertEqual(self.ending(end=end)[0], code)
            self.assertIn(words, self.ending(end=end)[1])
        lost = self.ending(state="lost", end=None, why="blue was lost.", began=5)
        self.assertEqual(lost[0], 242)
        self.assertIn("lost: blue was lost. Run it again if", lost[1])
        # Without a word that it began, it may have run all the same.
        for why in ("Job 4 did not succeed.", "A lost machine may have run it since the last copy.", "Machine declared lost."):
            said = self.ending(state="lost", end=None, why=why)[1]
            self.assertIn(f"lost, not known to have run: {why} Run it again if a second run is safe", said)
            self.assertNotIn("did not run", said)
        self.assertTrue(self.ending(state="lost", end=None, why="Not started: x of job 4 was kept until then; make it again")[1].rstrip().endswith(
            ": did not start: x of job 4 was kept until then; make it again"))
        self.assertEqual(self.ending(state="cancelled", end=None)[0], 242)

    def test_figures_far_too_high_are_told(self):
        end = {"exit": 0, "why": "exit", "began": 100, "ended": 200, "cpu_s": 150, "peak_gb": 2.2}
        self.assertIn("used 1.5 of 8 cores, 2.2 of 16 GB (--cores 2 --gb 3 would do)",
                      self.ending(end=end, asked={"cores": 8, "gb": 16})[1])
        self.assertNotIn("would do", self.ending(end=end, asked={"cores": None, "gb": None})[1])
        self.assertIn("--gb 3 next time", self.ending(end=end, asked={"cores": 8, "gb": 2})[1])
        self.assertNotIn("would do", self.ending(end={**end, "why": "limit"}, asked={"cores": 8, "gb": 16})[1])

    # --- the real command ---

    def until(self, what):
        end = time.time() + 20
        while not what():
            self.assertLess(time.time(), end)
            time.sleep(0.02)

    def test_a_signal_leaves_the_job_and_says_how_to_come_back(self):
        self.pool.play = lambda job: self.pool.change(job["id"], state="running", machine="blue", log=b"abc\n")
        for name in (signal.SIGTERM, signal.SIGINT):
            command = self.command("run", "--", "sleep 100")
            self.assertEqual(command.stdout.readline(), "abc\n")
            time.sleep(.3)          # it notes how far it has shown the log after it has shown it
            command.send_signal(name)
            _, err = command.communicate(timeout=20)
            number = max(self.pool.jobs)
            self.assertEqual(command.returncode, 243, err)
            self.assertIn(f"job {number} goes on. To come back: devcloud logs -f --from 4 {number}. To end it: devcloud cancel "
                          f"{number}", err)
            self.assertNotIn("Traceback", err)

    def test_a_signal_that_strikes_while_an_object_is_cleared_away(self):
        program = ("import os, signal, time\nfrom pool.client import run\nrun.interruptible()\nclass Last:\n    def __del__(self):\n"
                   "        os.kill(os.getpid(), signal.SIGTERM)\n        time.sleep(.05)\ntry:\n    Last()\n    time.sleep(20)\n"
                   "except run.Left:\n    print('left')")
        root = str(pathlib.Path(run.__file__).resolve().parents[2])
        done = subprocess.run([sys.executable, "-c", program], env={**os.environ, "PYTHONPATH": root}, capture_output=True, text=True, timeout=15)
        self.assertEqual((done.stdout, done.stderr), ("left\n", ""))

    def test_a_signal_while_the_answer_is_out(self):
        self.pool.cut_after["POST", "/v1/jobs"] = 99
        self.pool.cut["POST", "/v1/jobs"] = 0
        command = self.command("run", "--detach", "--", "x")
        self.until(lambda: self.pool.jobs)
        time.sleep(0.2)
        command.send_signal(signal.SIGTERM)
        _, err = command.communicate(timeout=20)
        self.assertEqual(command.returncode, 243, err)
        self.pool.cut_after.clear()
        self.assertEqual(self.client("run", "--detach", "--key", err.strip()[-32:])[1], "412\n")

    def test_an_output_nobody_reads_on_leaves_the_job(self):
        def play(job):
            self.pool.change(412, state="running", machine="blue", log=b"first\n")
            time.sleep(0.3)
            for _ in range(20):
                self.pool.change(412, log=b"x" * 70_000)
                time.sleep(0.01)
        self.pool.play = play
        command = self.command("run", "--", "x")
        head = subprocess.run(["head", "-1"], stdin=command.stdout, capture_output=True, text=True, timeout=20)
        command.stdout.close()
        err = command.stderr.read()
        command.stderr.close()
        self.assertEqual((head.stdout, command.wait(timeout=20)), ("first\n", 243), err)
        self.assertIn("job 412 goes on", err)
        self.assertNotIn("Traceback", err)

    def test_the_status_through_the_real_command(self):
        self.pool.run_all(exit=7)
        command = self.command("run", "--", "x")
        out, err = command.communicate(timeout=20)
        self.assertEqual((command.returncode, out), (7, "hello\n"), err)

    # --- refusals ---

    def test_every_refusal_is_240_and_says_what_to_do(self):
        for argv, words in ((["run"], "after --"), (["run", "--cores", "x", "--", "y"], "--help"),
                            (["run", "--limit", "5", "--", "y"], "1h30m"), (["run", "--after", "x:y", "--", "y"], "412:build/bin"),
                            (["run", "--after", "4:../y", "--", "y"], "412:build/bin"), (["run", "--out", "/x", "--", "y"], "--out"),
                            (["run", "--env", "NOT_SET_HERE", "--", "y"], "NAME=value"), (["run", "--key", "z"], "32 hex"),
                            (["run", "--key", "0" * 32], "Give the command too"), (["ps", "--", "y"], "no command"),
                            (["logs", "7"], "job 7 is not known")):
            code, out, err = self.client(*argv)
            self.assertEqual((code, out), (240, ""), argv)
            self.assertIn(words, err)
        self.assertEqual(self.pool.jobs, {})

    def test_settings(self):
        self.settings.write_text(json.dumps({"url": self.pool.url, "token": "old"}))
        code, _, err = self.client("run", "--", "x")
        self.assertEqual(code, 240)
        self.assertIn("get another with: devcloud pool coordinator", err)
        self.settings.write_text("{")
        self.assertIn("can't be used", self.client("top")[2])
        self.settings.unlink()
        self.assertIn("not set up for a pool", self.client("top")[2])

    def test_a_hosts_installed_copy_hands_over_to_the_marketplace_copy(self):
        import shutil
        market, program = self.tmp / "market", self.tmp / "copy/boot/devcloud"
        shutil.copytree(_path.DEVCLOUD / "boot", program.parent, ignore=shutil.ignore_patterns("__pycache__"))
        text = program.read_text()
        self.assertIn('MARKETPLACE = "/var/lib/devcloud/marketplaces/doperpowers/devcloud"\n', text)
        program.write_text(text.replace("/var/lib/devcloud/marketplaces/doperpowers/devcloud", str(market)))
        ask = lambda: subprocess.run([sys.executable, str(program), "run", "--", "a b"], capture_output=True, text=True, timeout=20)  # noqa: E731
        done = ask()
        self.assertEqual((done.returncode, done.stdout), (240, ""), done.stderr)
        self.assertIn("no pool commands", done.stderr)
        (market / "pool").mkdir(parents=True)
        (market / "bin").mkdir()
        (market / "bin/devcloud").write_text("#!/bin/sh\nprintf '%s|' \"$@\"\nexit 7\n")
        (market / "bin/devcloud").chmod(0o755)
        done = ask()
        self.assertEqual((done.returncode, done.stdout), (7, "run|--|a b|"), done.stderr)

    def test_words(self):
        self.assertEqual([common.span(s) for s in (0, 3.14, 59.7, 125, 120, 3900, 90000)],
                         ["0s", "3.1s", "1m", "2m05s", "2m", "1h05m", "1d1h"])
        self.assertEqual([common.seconds(t) for t in ("90s", "20m", "1h30m", "2d")], [90, 1200, 5400, 172800])
        now = 1_800_000_000
        self.assertEqual(run.why({"text": "blue is full.", "until": now + 600}, now),
                         f"blue is full, until about {common.clock(now + 600, now)} (in 10m)")
        self.assertEqual(run.why({"text": f"blue is full until {common.clock(now + 600, now)}", "until": now + 600}, now),
                         f"blue is full until {common.clock(now + 600, now)}")
        self.assertEqual(run.why({"text": "blue is full", "until": now - 5}, now), "blue is full, longer than expected")


class HoldTest(ClientBase):
    def test_it_returns_once_the_machine_is_ones_own(self):
        def play(job):
            time.sleep(0.05)
            self.pool.change(412, reason=None, state="granted", machine="blue", granted=job["submitted"] + 3)
            self.pool.change(412, state="running", began=job["submitted"] + 4)
            time.sleep(0.05)
            self.pool.change(412, log=b"held\n")
        self.pool.play = play
        code, out, err = self.client("hold", "blue", "--for", "3h")
        self.assertEqual((code, out), (0, "blue\n"), err)
        self.assertIn("job 412 waits: blue's cores", err)
        self.assertIn("until nobody has used it for 15m or for 3h00m at most. On it: devcloud ssh blue", err)
        asked = self.job()["submission"]
        self.assertEqual((asked["needs"]["alone"], asked["once"], asked["on"], asked["limit_s"], asked["name"]), (True, True, "blue", 10800, "hold blue"))
        self.assertIsNone(asked["needs"]["os"])

    def test_one_that_is_cancelled_while_it_waits(self):
        self.pool.play = lambda job: self.pool.change(412, state="cancelled", ended=time.time())
        code, out, err = self.client("hold", "blue")
        self.assertEqual((code, out), (common.NO_STATUS, ""))
        self.assertIn("job 412: cancelled", err)

    def test_what_runs_there_ends_when_nobody_uses_it(self):
        from pool.client import hold
        began = time.monotonic()
        done = subprocess.run([sys.executable, "-c", hold.SCRIPT.replace("> .5", "> 1e9").replace("sshd[", "no-such[").replace("> 50", "> 100"), "2"], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.stdout, done.stderr), ("held\nnobody used it any more\n", ""))
        self.assertGreater(time.monotonic() - began, 1.9)


if __name__ == "__main__":
    unittest.main()
