"""A pool machine that goes away: what the runner says when it is asked to leave, the outputs it sends away before, and the
machine that switches itself off. Real runners against the stand-in coordinator, and the store alone for what takes long."""

import concurrent.futures
import http.client
import io
import json
import os
import pathlib
import tarfile
import tempfile
import time
import unittest
import urllib.parse
from unittest import mock

import pool_runner_standin as standin
from pool import wire
from pool.runner import leave, loop, machine, outputs, procs, record

PROGRAM = str(pathlib.Path(standin.__file__).resolve())
DAY = 86400


class Case(standin.Case):
    def machine(self, name="m", start=True, **config):
        m = super().machine(name, False, **config)
        self.people = self.base / "people"
        self.people.write_text("0")
        m.env["PEOPLE"] = str(self.people)
        return self.up(m) if start else m

    @staticmethod
    def up(m, dies_at=0):
        return m.start(PROGRAM, "runner", str(dies_at))

    def restart(self, m):
        m.kill()
        heard = len(self.c.reports)
        self.up(m)
        self.c.until(lambda: len(self.c.reports) > heard, "the runner again")


class Leaves(Case):
    def test_it_goes_and_takes_nothing_until_it_is_to_stay(self):
        c, m = self.c, self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, "mkdir -p out/d; echo one > out/f; chmod 750 out/f; echo two > out/d/x; ln -s x out/d/l", commit, out=["out/f", "out/d/"])
        self.assertEqual(c.over(1)["outputs"], ["out/d/", "out/f"])
        self.assertTrue(c.facts["leaves"])
        self.assertIsNone(c.reports[-1]["leaving"])
        self.assertEqual(c.ask(5), {"change": 5, "ok": True, "kept_until": None})
        self.assertEqual({key: len(x) for key, x in c.outputs.items()}, {(1, "out/f"): 1, (1, "out/d"): 1})
        for path, tar in (("out/f", "0"), ("out/d", "1")):
            (query, file), = c.outputs[(1, path)]
            status, headers, body = self.served(f"1-1/{path}")
            self.assertEqual((status, file.read_bytes()), (200, body))
            self.assertEqual((query["attempt"], query["tar"]), ("1", tar))
            self.assertAlmostEqual(int(query["until"]), c.attempts[(1, 1)]["end"]["ended"] + wire.KEEP_OUTPUT_S, delta=1)
        self.assertEqual((c.outputs[(1, "out/f")][0][0]["mode"], self.served("1-1/out/f")[1]["X-Mode"]), ("750", "750"))
        # it keeps to its yes, and so does the runner after it, before it has heard anything
        c.grant(2, f"touch {self.base}/ran", commit)
        self.assertIn("leaving", c.over(2)["why"])
        self.assertFalse(c.attempts[(2, 1)]["job_fault"])
        self.restart(m)
        c.until(lambda: c.said[-1] and c.said[-1]["ok"], "the same answer")
        c.grant(3, f"touch {self.base}/ran", commit)
        self.assertEqual(c.over(3)["state"], "refused")
        # until it is not asked any more: also by a grant that comes with that very answer
        with c.changed:
            c.leave = None
            c.grant(4, "echo here", commit)
        self.assertEqual((c.over(4)["state"], c.log(4)), ("ended", "here\n"))
        self.assertIsNone(c.reports[-1]["leaving"])
        self.assertFalse((self.base / "ran").exists() or (m.home / "store/leaving.json").exists())
        # what this coordinator has it is not sent again, by the next runner either; another one has nothing
        self.restart(m)
        self.assertTrue(c.ask(6)["ok"])
        self.assertEqual([len(x) for x in c.outputs.values()], [1, 1])
        c.generation = 2
        c.said.clear()
        c.change()
        c.until(lambda: c.reports[-1]["generation"] == 2 and c.said and c.said[-1] and c.said[-1]["ok"], "an answer to the new one")
        self.assertEqual([len(x) for x in c.outputs.values()], [2, 2])

    def served(self, path):
        at = urllib.parse.urlsplit(self.c.facts["serve"])
        line = http.client.HTTPConnection(at.hostname, at.port)
        self.addCleanup(line.close)
        line.request("GET", f"/out/{path}", headers={"X-Ticket": wire.ticket(wire.digest(self.c.token), path, int(time.time()) + 60)})
        answer = line.getresponse()
        return answer.status, answer.headers, answer.read()

    def test_no(self):
        c, commit = self.c, self.c.state({"a": "1"})
        self.machine()
        c.grant(1, f"while [ ! -e {self.base}/go ]; do sleep 0.05; done", commit)
        c.reached(1, "running")
        self.assertEqual(c.ask(1), {"change": 1, "ok": False, "why": "job 1 is running here"})
        c.unask()
        (self.base / "go").touch()
        c.over(1)
        self.people.write_text("2")
        self.assertIn("connected", c.ask(2)["why"])
        c.grant(2, "true", commit)              # a no is no promise
        self.assertEqual(c.over(2)["state"], "ended")
        self.people.write_text("0")
        self.assertTrue(c.ask(3)["ok"])

    def test_no_room_there(self):
        c = self.c
        self.machine()
        c.grant(1, "mkdir o; head -c 60000000 /dev/zero > o/big; echo x > o/small", c.state({"a": "1"}), out=["o/big", "o/small"])
        ended = c.over(1)["end"]["ended"]
        c.answers = [507]             # said before the body was read
        self.assertEqual(c.ask(1)["why"], "the output o/big of job 1 could not be sent away: it does not fit")
        c.unask()
        c.answers = [507]
        said = c.ask(2, "stop")
        self.assertTrue(said["ok"])
        self.assertAlmostEqual(said["kept_until"], ended + wire.KEEP_OUTPUT_S, delta=1)
        self.assertEqual(list(c.outputs), [(1, "o/small")])
        c.unask()
        self.assertEqual(c.ask(3), {"change": 3, "ok": True, "kept_until": None})
        c.unask()
        self.assertEqual(sorted(c.outputs), [(1, "o/big"), (1, "o/small")])

    def test_a_way_that_breaks(self):
        c = self.c
        self.machine()
        c.grant(1, "echo x > x", c.state({"a": "1"}), out=["x"])
        c.over(1)
        c.answers = [0, 503]
        self.assertTrue(c.ask(1)["ok"])
        self.assertEqual(c.outputs[(1, "x")][0][1].read_text(), "x\n")

    @unittest.skipUnless(procs.LINUX, "reads /proc")
    def test_gigabytes(self):
        """Sent without being held in memory; meanwhile the runner lives on, and leaves off when it is to stay."""
        c, m = self.c, self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, "mkdir o; truncate -s 1500M o/big; echo x > o/small", commit, out=["o", "o/big"])
        c.over(1, seconds=120)
        c.slowly = 0.05
        c.leave = {"change": 1, "how": "delete"}
        c.change()
        c.until(lambda: c.sending > 50 << 20, "some of it")
        reports = len(c.reports)
        self.assertIsNone(c.said[-1])
        self.assertEqual(self.served("1-1/o/small")[0], 200)
        c.grant(2, "echo beside", commit)            # nothing is promised yet
        self.assertEqual(c.over(2)["state"], "ended")
        self.assertGreater(len(c.reports), reports)
        c.leave = None
        c.change()
        reached, until = None, time.monotonic() + 30          # what the two sockets hold already arrives yet
        while reached != c.sending and time.monotonic() < until:
            reached = c.sending
            time.sleep(1)
        self.assertEqual((c.sending, c.outputs), (reached, {}))
        c.slowly = 0
        self.assertTrue(c.ask(2)["ok"])
        self.assertEqual({k: v[0][1].stat().st_size for k, v in c.outputs.items() if k[1] == "o/big"}, {(1, "o/big"): 1500 << 20})
        with tarfile.open(c.outputs[(1, "o")][0][1]) as tar:
            self.assertEqual([(x.name, x.size) for x in tar], [(".", 0), ("./big", 1500 << 20), ("./small", 2)])
        peak = next(line for line in (pathlib.Path("/proc") / str(m.process.pid) / "status").read_text().splitlines() if line.startswith("VmHWM"))
        self.assertLess(int(peak.split()[1]), 200 << 10, peak)

    def test_a_runner_that_dies_while_it_leaves(self):
        """At each boundary of it: after a yes nothing starts, and the coordinator has the outputs whole."""
        first = 10 ** 6 + int.from_bytes(os.urandom(3), "big") * 1000

        def trial(n):
            base = self.base / str(n)
            base.mkdir()
            c = standin.Coordinator(base)
            self.addCleanup(c.server_close)
            self.addCleanup(c.shutdown)
            m = standin.Machine(c, base, systemd=False)
            self.addCleanup(m.end)
            (base / "people").write_text("0")
            m.env["PEOPLE"] = str(base / "people")
            commit = c.state({"a": "1"})
            self.up(m)
            c.grant(first + n, "echo x > x; echo y > y", commit, out=["x", "y"])
            c.over(first + n)
            c.until(lambda: (m.attempts / f"{first + n}-1/acked").exists(), "the end to be done with")
            m.kill()
            c.leave = {"change": n, "how": "delete"}
            self.up(m, n)
            c.until(lambda: m.process.poll() is not None or c.said[-1] and c.said[-1]["ok"], "death or the answer")
            time.sleep(0.5)
            died = m.process.poll() is not None
            promised = bool(c.said[-1])
            if died:
                if promised:           # what the next one hears first is a grant
                    c.reports.clear()
                    c.grant(first + n + 500, f"touch {base}/ran", commit, incarnation=f"{machine.boot_id()}/{(m.home / 'store/id').read_text()}")
                self.up(m)
                if promised:
                    self.assertEqual(c.over(first + n + 500)["state"], "refused", n)
                c.until(lambda: c.said[-1] and c.said[-1]["ok"], "the answer")
            self.assertFalse((base / "ran").exists())
            self.assertEqual({(k[1], v[-1][1].read_text()) for k, v in c.outputs.items()}, {("x", "x\n"), ("y", "y\n")}, n)
            m.kill()
            return died
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            died = list(pool.map(trial, range(1, 19)))
        self.assertGreater(sum(died), 6)
        self.assertFalse(all(died), "the last boundaries were not reached")


class SwitchesItselfOff(Case):
    def machine(self, start=True):
        self.off = self.base / "off"
        m = super().machine(start=False, self_stop=2, outside_cores=99, power_off=f"echo off >> {self.off}")
        m.env["REPORT_S"] = "0.5"
        return self.up(m) if start else m

    def stays(self, seconds=3):
        time.sleep(seconds)
        self.assertFalse(self.off.exists())

    def test_without_a_coordinator(self):
        c = self.c
        m = self.machine()
        c.incarnation()
        self.stays()                    # one that answers
        c.token, right = "another", c.token
        self.stays()                    # and be it with a no
        c.token = right
        self.people.write_text("1")
        c.away = True
        self.stays()
        self.assertIn("the machine stays on: somebody is connected", m.said())
        self.people.write_text("0")
        c.until(self.off.exists, "the machine to be switched off", 20)
        # it is on its way down: a coordinator that is back gives it nothing
        c.away = False
        c.grant(1, "true", c.state({"a": "1"}))
        self.assertIn("switching itself off", c.over(1)["why"])
        self.assertEqual(self.off.read_text(), "off\n")

    def test_the_time_begins_with_the_runner(self):
        c = self.c
        c.away = True
        m = self.machine(start=False)
        m.config.write_text(json.dumps({**json.loads(m.config.read_text()), "self_stop": 5, "outside_cores": 99}))
        for _ in range(3):
            self.up(m)
            self.stays(3.5)
            m.kill()
        self.up(m)
        c.until(self.off.exists, "the machine to be switched off", 20)

    def test_work_from_outside_the_pool(self):
        self.c.away = True
        m = self.machine(start=False)
        m.config.write_text(json.dumps({**json.loads(m.config.read_text()), "outside_cores": -1}))
        self.up(m)
        self.stays(5)
        self.assertIn("something outside the pool works here", m.said())

    def test_an_end_nobody_has_heard_of_and_a_job(self):
        c = self.c
        m = self.machine()
        c.grant(1, f"echo x > x; while [ ! -e {self.base}/go ]; do sleep 0.05; done", c.state({"a": "1"}), out=["x"])
        c.reached(1, "running")
        c.away = True
        self.stays()
        self.assertIn("job 1 is running here", m.said())
        (self.base / "go").touch()
        self.stays()
        self.assertIn("nobody has heard yet how 1-1 ended", m.said())
        c.away = False
        c.over(1)
        c.until(lambda: (m.attempts / "1-1/acked").exists(), "the end to be done with")
        c.away = True               # the output it still has stays on its disk
        c.until(self.off.exists, "the machine to be switched off", 20)

    def test_a_machine_that_cannot_be_switched_off(self):
        c = self.c
        m = self.machine(start=False)
        m.config.write_text(json.dumps({**json.loads(m.config.read_text()), "power_off": f"echo off >> {self.off}; echo not allowed; exit 1"}))
        self.up(m)
        c.incarnation()
        c.away = True
        c.until(lambda: self.off.exists() and "it cannot: not allowed" in m.said(), "a try", 20)
        c.away = False
        c.grant(1, "true", c.state({"a": "1"}))
        self.assertEqual(c.over(1)["state"], "ended")
        c.away = True
        c.until(lambda: self.off.read_text() == "off\noff\n", "another try", 30)


class Store(unittest.TestCase):
    """The rules by themselves, and what a runner makes of what another one left."""

    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(standin.shutil.rmtree, self.base, ignore_errors=True)
        (self.base / "config.json").write_text(json.dumps({"coordinator": "http://127.0.0.1:9", "name": "m", "token": "t", "systemd": False}))
        self.people = self.patched(machine, "people", return_value=0)
        self.patched(machine, "cloud", return_value=None)       # wherever the tests run
        self.sent = self.patched(wire, "request")
        self.last = None

    def patched(self, *what, **how):
        p = mock.patch.object(*what, **how)
        self.addCleanup(p.stop)
        return p.start()

    def runner(self):
        if self.last:
            self.last.alone.close()
        r = self.last = loop.Runner(self.base / "config.json")
        self.addCleanup(r.alone.close)
        r.thread = mock.Mock()
        r.load_attempts()
        return r

    def ended(self, r, job, *names, ago=0.0, acked=True):
        at = r.attempts_at / f"{job}-1"
        (at / "out").mkdir(parents=True)
        (at / "grant.json").write_text(json.dumps({"job": job, "attempt": 1, "generation": r.generation, "incarnation": r.incarnation, "submission": {}}))
        for name in names:
            (at / "out" / name).write_text(name)
        (at / "end.json").write_text(json.dumps({"exit": 0, "why": "exit", "began": 1, "ended": time.time() - ago, "log_bytes": 0}))
        (at / "kept.json").write_text(json.dumps({"outputs": list(names), "not_kept": {}}))
        a = r.attempts[at.name] = loop.Attempt(at)
        a.state, a.end, a.outputs, a.told = "ended", record.read(at / "end.json"), list(names), a.version
        if acked:
            r.settle({"acked": [[job, 1]]})
        return a

    def ask(self, r, change=1, how="delete", generation=0):
        r.heard({"generation": generation, "leave": {"change": change, "how": how}})
        r.leaving.attend()
        return r.leaving.answer

    def paths(self):
        return [urllib.parse.parse_qs(call.args[3].partition("?")[2])["path"][0] for call in self.sent.call_args_list]

    def test_short_of_room_the_old_outputs_go_to_the_coordinator_first(self):
        r, size, there = self.runner(), 30, lambda: [(a.at / "out").exists() for a in r.attempts.values()]
        r.config["disk_wanted_gb"] = 60
        for job, ago in ((1, 9 * 3600), (2, 8 * 3600), (3, 7 * 3600), (4, 2 * 3600), (5, 60)):
            self.ended(r, job, f"of {job}", ago=ago)
        r.keeping = {"2-1": {"of 2"}}
        with mock.patch.object(loop.machine, "disk_free", lambda _: 20), mock.patch.object(outputs, "bytes_in", lambda _: size * 1e9):
            for size, expected in ((70, ["of 1"]), (1, ["of 1", "of 3", "of 4"])):
                r.send_off()
                self.assertEqual(self.paths(), expected)
                for a in r.attempts.values():
                    a.to_go = min(a.to_go, 1e9)
            a = r.attempts["1-1"]
            self.assertEqual((a.outputs, list(a.not_kept), record.read(a.at / "kept.json")["outputs"]), ([], ["of 1"], []))
            r.clear_moved()                 # the coordinator doesn't know yet, and sends jobs here
            for a in r.attempts.values():
                a.told = a.version
            for later, left in ((0, [True] * 5), (600, [True] * 5), (700, [False, True, False, False, True])):       # tickets hold for so long
                with mock.patch.object(loop.time, "monotonic", lambda t=time.monotonic() + later: t):
                    r.clear_moved()
                self.assertEqual(there(), left)

    def test_where_the_cloud_bills_what_leaves_it_large_outputs_stay_until_their_room_is_needed_and_small_ones_are_sent(self):
        r = self.runner()
        r.config["disk_wanted_gb"], r.facts["cloud"] = 60, {"name": "google", "network": "n", "zone": "us-west4-a"}
        for job, ago in ((1, 20), (2, 15), (3, 9), (4, 4), (5, 2)):
            self.ended(r, job, f"of {job}", ago=ago * 3600)
        r.keeping = {"1-1": {"of 1"}}
        size = {"3-1": 1000}
        left = lambda: [a.job for a in r.attempts.values() if a.outputs]
        with mock.patch.object(outputs, "bytes_in", lambda at: size.get(at.parent.name, 1 << 30)):
            for free, after in ((85, [1, 2, 4, 5]), (85, [1, 4, 5]), (20, [1, 5])):       # what is wanted isn't known yet; trees could still go; and then not
                with mock.patch.object(loop.machine, "disk_free", lambda _: free):
                    r.send_off()
                self.assertEqual((left(), self.paths()), (after, ["of 3"]))
                r.wants_at = time.monotonic()
        a = r.attempts["2-1"]
        self.assertRegex(a.not_kept["of 2"], "kept for 15 hours, until its machine needed the room")
        a.told = a.version
        r.clear_moved()
        outputs.READERS[a.key] += 1         # somebody began to read while that was still allowed
        self.addCleanup(outputs.READERS.clear)
        for later, there in ((0, True), (700, True), (700, False)):
            with mock.patch.object(loop.time, "monotonic", lambda t=time.monotonic() + later: t):
                r.clear_moved()
            self.assertEqual((a.at / "out").exists(), there)
            if later:
                outputs.READERS[a.key] = 0

    def test_outputs_that_changed_while_they_were_sent_stay(self):
        r = self.runner()
        a, b = self.ended(r, 1, "one", ago=9 * 3600), self.ended(r, 2, "two", ago=8 * 3600)
        self.assertIsNone(r.leaving.send_off(a))
        a.outputs.append("late")
        r.expire(a, time.time())
        self.assertIsNone(r.leaving.send_off(b))
        r.heard({"generation": 5})          # a coordinator that has nothing of it
        r.expire(b, time.time())
        self.assertEqual((a.outputs, b.outputs), (["one", "late"], ["two"]))

    def test_what_is_owed(self):
        r = self.runner()
        for job, ago in ((1, 4 * DAY), (2, 4 * DAY), (3, DAY)):
            self.ended(r, job, f"of {job}", ago=ago)
        r.wanting({"reserved": [], "keep": [{"job": 2, "attempt": 1, "path": "of 2"}]})
        r.heard({"generation": 0, "keep": r.wants["keep"], "leave": {"change": 1, "how": "delete"}})
        r.leaving.attend()
        self.assertTrue(r.leaving.answer["ok"])
        self.assertEqual(self.paths(), ["of 2", "of 3"], "past its days and named by nobody it is no loss")
        untils = [int(urllib.parse.parse_qs(call.args[3])["until"][0]) - time.time() for call in self.sent.call_args_list]
        self.assertAlmostEqual(untils[0], DAY, delta=5)
        self.assertAlmostEqual(untils[1], 2 * DAY, delta=5)

    def test_what_the_coordinator_lacks(self):
        r = self.runner()
        a = self.ended(r, 1, acked=False)
        with mock.patch.object(leave, "DELIVER_S", 0.5):
            self.assertIn("does not have everything yet of 1-1", self.ask(r)["why"])
        with mock.patch.object(leave.time, "sleep", lambda _: r.settle({"acked": [[1, 1]]})):       # it gets there meanwhile
            self.assertTrue(self.ask(r, 2)["ok"])
        r.changed(a)                 # news that nobody has yet
        with mock.patch.object(leave, "DELIVER_S", 0.5):
            self.assertFalse(self.ask(r, 3)["ok"])

    def test_the_matter_is_dropped(self):
        r = self.runner()
        self.ended(r, 1, "x")

        def dropped(*_, **__):
            r.heard({"generation": 0})
        self.sent.side_effect = dropped
        self.assertIsNone(self.ask(r))
        self.assertIsNone(r.leaving.refusal())
        self.ended(r, 2, "y")
        self.sent.side_effect = lambda *_, **__: r.heard({"generation": 0, "leave": {"change": 2, "how": "stop"}})
        self.ask(r, 1)
        self.assertIsNone(r.leaving.answer, "the answer to another question")
        r.leaving.attend()
        self.assertEqual(r.leaving.answer, {"change": 2, "ok": True, "kept_until": None})

    def test_a_large_output_stays_on_a_disk_that_stays(self):
        r = self.runner()
        self.ended(r, 1, "large")
        with mock.patch.object(leave, "LARGE", 4):
            said = self.ask(r, how="stop")
            self.assertAlmostEqual(said["kept_until"], time.time() + 3 * DAY, delta=5)
            self.assertEqual((said["ok"], self.paths()), (True, []))
            self.assertTrue(self.ask(r, 2, "delete")["ok"])
        self.assertEqual(self.paths(), ["large"])

    def test_a_pipe_among_the_outputs_does_not_hold_it_up(self):
        r = self.runner()
        a = self.ended(r, 1, "x")
        os.mkfifo(a.at / "out/pipe")
        a.outputs.append("pipe")
        self.assertTrue(self.ask(r)["ok"])
        self.assertEqual(self.paths(), ["x"])

    def test_an_output_that_does_not_get_there(self):
        r = self.runner()
        self.ended(r, 1, "x")
        self.sent.side_effect = wire.Unreachable("nobody there")
        with mock.patch.object(leave, "FAILING_S", 0):
            self.assertIn("nobody there", self.ask(r)["why"])
        self.sent.reset_mock(side_effect=True)
        self.sent.side_effect = wire.WireError(400, {"error": "no such job"})
        self.assertIn("no such job", self.ask(r, 2)["why"])
        self.assertEqual(self.sent.call_count, 1)

    def test_a_yes_and_the_next_boot(self):
        r = self.runner()
        self.assertTrue(self.ask(r)["ok"])
        r = self.runner()
        self.assertIn("leaving", r.leaving.refusal())
        self.assertIsNone(r.leaving.answer, "said to somebody who has not asked this runner")
        r.heard({"generation": 3, "leave": {"change": 1, "how": "delete"}})
        self.assertIsNone(r.leaving.answer, "a promise to an earlier generation, which had other things")
        self.assertIn("leaving", r.leaving.refusal())
        r.leaving.attend()
        self.assertTrue(r.leaving.answer["ok"])
        r = self.runner()
        r.heard({"generation": 2})
        self.assertIsNotNone(r.leaving.refusal(), "ended by a coordinator that is not the one any more")
        with mock.patch.object(machine, "boot_id", lambda: "another-boot"):
            r = self.runner()
            self.assertIsNone(r.leaving.refusal())
        self.assertIsNone(self.runner().leaving.refusal())

    def test_a_no_after_a_yes_ends_the_promise(self):
        r = self.runner()
        self.ask(r)
        self.people.return_value = 1
        self.assertFalse(self.ask(r, 2)["ok"])
        self.assertIsNone(r.leaving.refusal())

    def test_a_fault_of_its_own_is_a_no(self):
        r = self.runner()
        self.people.side_effect = RuntimeError("what is this")
        self.assertEqual(self.ask(r), {"change": 1, "ok": False, "why": "what is this"})

    def test_a_stop_first_brings_the_workspaces_to_the_disk(self):
        r = self.runner()
        w = r.spaces.make({"submission": {"project": "a/b", "worktree": "w"}, "workspace": None}, None, 1)
        w.save(job=1, attempt=1, unsynced=machine.boot_id())
        self.ask(r, 1, "stop")
        self.assertIsNone(w.state["unsynced"])


class Packed(unittest.TestCase):
    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(standin.shutil.rmtree, self.base, ignore_errors=True)

    def test_a_directory_is_what_tarfile_makes_of_it(self):
        at = self.base / "d"
        (at / ("long" * 30) / ("name" * 30)).mkdir(parents=True)
        (at / "empty").touch()
        (at / "exact").write_bytes(b"x" * 1024)
        (at / "ü \n").write_text("strange")
        with open(os.fsencode(at) + b"/not-utf-8-\xff" if procs.LINUX else at / "plain", "w") as f:
            f.write("strange")
        (at / "large").write_bytes(os.urandom(3 * outputs.CHUNK + 17))
        os.link(at / "exact", at / "same")
        os.symlink("nowhere", at / "link")
        os.mkfifo(at / "pipe")
        (at / "exact").chmod(0o4755)
        for tail in (0, 1, 9000):          # around the end of a record
            (at / "tail").write_bytes(b"t" * tail)
            whole = io.BytesIO()
            with tarfile.open(fileobj=whole, mode="w|", bufsize=outputs.CHUNK) as tar:
                tar.add(at, arcname=".")
            is_tar, _, length, pieces = outputs.packed(at)
            pieces = list(pieces)
            self.assertEqual((is_tar, length, b"".join(pieces) == whole.getvalue()), (True, len(whole.getvalue()), True))
            self.assertLessEqual(max(map(len, pieces)), 3 * outputs.CHUNK)

    def test_what_changes_meanwhile_is_not_sent_as_whole(self):
        at = self.base / "f"
        for now in (b"12", b""):
            at.write_bytes(b"1234")
            pieces = outputs.packed(at)[3]
            at.write_bytes(now)
            with self.assertRaises(outputs.Unread):
                list(pieces)
        (self.base / "d").mkdir()
        (self.base / "d/f").write_bytes(b"1234")
        pieces = outputs.packed(self.base / "d")[3]
        (self.base / "d/more").write_bytes(b"1" * 20000)
        with self.assertRaises(outputs.Unread):
            list(pieces)


if __name__ == "__main__":
    unittest.main()
