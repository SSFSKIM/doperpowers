#!/usr/bin/env python3
"""The parts of the live rig (move_live/) that need no machine: its processes and its disk as this system shows them, and
what it gives a Linux container, with a stand-in for docker. The rig itself is in no gate.

Run: python3 -B sminos/tests/test_move_live.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "move_live"))
BASE = os.path.realpath(tempfile.mkdtemp(prefix="sml", dir="/tmp"))
os.environ.update(RIG_LIVE=BASE, RIG_ROOT=os.path.join(BASE, "r"))
import common as C  # noqa: E402
import container  # noqa: E402
import judge  # noqa: E402
import local  # noqa: E402
import rig  # noqa: E402


def tearDownModule():
    shutil.rmtree(BASE, ignore_errors=True)


class Processes(unittest.TestCase):
    def test_a_process_is_named_and_its_record_known(self):
        p = subprocess.Popen(["sleep", "60"])
        try:
            name = C.started(p.pid)
            self.assertTrue(name)
            time.sleep(1.1)
            self.assertEqual(name, C.started(p.pid))
            rec = {"pid": p.pid, "procStart": C.as_engine(p.pid), "startedAt": time.time() * 1000}
            for procStart, alive in ((rec["procStart"], True), ("11" if C.LINUX else "Sat Jan 01 00:00:00 2022", False)):
                C.write(os.path.join(C.config(BASE), "sessions", "1.json"), {**rec, "procStart": procStart})
                self.assertEqual([alive], [alive for _, alive in C.sessions(BASE)])
        finally:
            p.kill()
        C.until(lambda: not C.started(p.pid), 5, 0.05)
        self.assertEqual("", C.started(p.pid))      # ended, and not yet waited for
        p.wait()
        self.assertEqual("", C.started(p.pid))

    def test_what_the_rig_left_running_is_found_by_its_environment(self):
        env = {k: v for k, v in os.environ.items() if k != "RIG_ROOT"}
        # python, since macOS shows no environment of a system binary
        run = [sys.executable, "-c", "import time; time.sleep(60)"]
        ours = subprocess.Popen(run, env={**env, "RIG_ROOT": local.ROOT})
        other = subprocess.Popen([*run, local.ROOT], env={**env, "RIG_ROOT": local.ROOT + "x"})
        try:
            time.sleep(1)
            pids = {p for p, _ in local.left_over()}
            self.assertEqual((True, False), (ours.pid in pids, other.pid in pids))
        finally:
            for p in (ours, other):
                p.kill()
                p.wait()

    def tree(self):
        """An engine's place: a process with a child, and its record as the rig finds it."""
        p = subprocess.Popen([sys.executable, "-c", "import subprocess, time\nsubprocess.Popen(['sleep', '300'])\nprint(1, flush=True)\ntime.sleep(300)"],
                             stdout=subprocess.PIPE)
        p.stdout.readline()
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close()))
        [(child, start)] = local.descendants([p.pid])
        self.addCleanup(lambda: C.end(child, C.started(child), 1))
        self.assertEqual(start, C.started(child), "one name for a process, whoever looks")
        return p, child, start

    def test_the_fault_that_takes_a_sessions_commands_finds_them(self):
        p, child, _ = self.tree()
        got = []
        with mock.patch.object(C, "sessions", lambda root: [({"pid": p.pid, "sessionId": "s"}, True)]):
            t = threading.Thread(target=lambda: got.append(local.kill_commands("s", 60)))
            t.start()
            time.sleep(1.5)     # it has seen the child by now
            p.kill()
            t.join(30)
        self.assertEqual([child], got[0]["killed"])
        self.assertTrue(C.until(lambda: not C.started(child), 5, 0.05))

    def test_a_command_that_is_gone_or_has_no_name_is_none_that_was_ended(self):
        p, child, start = self.tree()
        with mock.patch.object(local, "descendants", lambda pids: [(child, "another's"), (99999998, start), (child, start)]), \
                mock.patch.object(C, "sessions", lambda root: [({"pid": p.pid, "sessionId": "s"}, True)]):
            t = threading.Timer(1, p.kill)
            t.start()
            self.assertEqual([child], local.kill_commands("s", 60)["killed"])
        self.assertNotIn(p.pid, local.table(), "it ended and is not collected")
        with mock.patch.object(C.P, "asked", side_effect=C.P.Unknown("process 1 could not be looked at")):
            self.assertIn("could not be looked at", C.end(1, "x", 0))

    def test_what_is_left_over_is_ended_and_not_called_gone(self):
        _, child, start = self.tree()
        C.end(child, start, 5)
        self.assertEqual("", C.started(child))

    def test_a_process_s_note_stays_until_it_surely_ended(self):
        path = os.path.join(BASE, "run", "x.pid")
        pid = C.spawn(BASE, "x", ["sleep", "60"], dict(os.environ))
        with mock.patch.object(C.P, "asked", side_effect=C.P.Unknown("process %d could not be looked at" % pid)):
            self.assertNotIn(C.stop(BASE, "x"), C.ENDED)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(pid, C.running(BASE, "x"))
        self.assertIn(C.stop(BASE, "x"), C.ENDED)
        self.assertFalse(os.path.exists(path))
        os.waitpid(pid, 0)
        made, real = [], subprocess.Popen
        with mock.patch.object(C.subprocess, "Popen", lambda *a, **k: made.append(real(*a, **k)) or made[0]), \
                mock.patch.object(C.P, "asked", side_effect=C.P.Unknown("no")), self.assertRaises(C.P.Unknown):
            C.spawn(BASE, "x", ["sleep", "60"], dict(os.environ))
        self.assertIsNotNone(made[0].poll(), "nobody would find it again")
        self.assertFalse(os.path.exists(path))

    def test_the_sampler_goes_on_after_a_read_that_failed(self):
        looks = iter([[({"sessionId": "s", "pid": os.getpid()}, True)], C.P.Unknown("no"), [], KeyboardInterrupt()])

        def sessions(root, wait=0):
            got = next(looks)
            if isinstance(got, BaseException):
                raise got
            return got
        with mock.patch.object(C, "sessions", sessions), mock.patch.object(local.time, "sleep"), self.assertRaises(KeyboardInterrupt):
            local.sample()
        rows = list(C.lines(os.path.join(local.ROOT, "run", "samples.jsonl")))
        self.assertEqual([1, 0], [r["round"] for r in rows if "round" in r])
        self.assertEqual([1, 0], [len(r["procs"]) for r in rows if r["session"] == "s"])

    def test_a_gap_in_the_sampling_fails_the_run(self):
        case = object.__new__(judge.Case)
        case.d, case.acts, case.names = {"started": 1000, "moves": 0}, {}, {"main": "main"}
        case.rows = {"main": [{"type": "assistant", "requestId": "r", "timestamp": "1970-01-01T00:17:40Z"}]}   # 1060
        procs = [{"pid": 5, "start": "x"}]
        for rounds, says in ((range(1000, 1060, 2), []), ([*range(1000, 1020), *range(1040, 1060)], ["rig-a was not sampled"]),
                             (range(1000, 1030), ["rig-a was not sampled"]), ([], ["rig-a was not sampled"])):
            case.got = {"rig-a": {"rounds": list(rounds), "samples": [{"at": 1001, "procs": procs}], "transcript": None}}
            why, _ = case.copies()
            self.assertEqual(len(says), len(why), why)
            self.assertTrue(all(w.startswith(s) for w, s in zip(why, says)), why)

    @unittest.skipUnless(C.LINUX, "a disk image on macOS")
    def test_a_disk_is_filled_by_what_is_held_and_given_back(self):
        os.makedirs(local.ROOT, exist_ok=True)
        with mock.patch.object(os.path, "ismount", lambda _: True), \
                mock.patch.object(local, "free", lambda: {"free_mb": 150}):
            local.disk_fill(50)
            self.assertEqual(100 << 20, os.stat(os.path.join(local.ROOT, "ballast")).st_blocks * 512 >> 20 << 20)
            local.disk_free()


class Container(unittest.TestCase):
    TOKEN = "a-token-that-nobody-is-to-find"

    def setUp(self):
        self.home = tempfile.mkdtemp(dir=BASE)
        C.write(os.path.join(self.home, ".claude", "settings.json"), {"env": {
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:8641/x", "ANTHROPIC_AUTH_TOKEN": self.TOKEN, "OTHER": "not the route's"}})
        self.m = C.Machine("b", {"name": "rig-l", "ssh": "rig-l", "python": "/usr/bin/python3", "claude": "/opt/claude/claude",
                                 "disk_gb": 5, "container": {"engine": "1.2.3", "port": 2299, "timezone": "UTC"}, "hosts": {"rig-a": "rig-a"}})
        self.docker, self.sent = [], []

        def docker(m, *args, check=True, stdin=None, timeout=120):
            self.docker.append((args, stdin))
            return "" if args[0] == "inspect" else "27.0"

        def sh(command, stdin=None, check=True, **_):
            self.sent.append((command, stdin))
            return mock.Mock(returncode=0) if not check else ""
        self.m.sh = sh
        for what in (mock.patch.object(container, "docker", docker), mock.patch.object(container, "sshd_here"),
                     mock.patch.object(C, "REAL_HOME", self.home)):
            what.start()
            self.addCleanup(what.stop)

    def test_the_model_route_goes_to_memory_alone(self):
        container.up(self.m)
        said = [(c, i) for c, i in self.sent if self.TOKEN in c + (i or "")]
        self.assertEqual(1, len(said))
        self.assertTrue(said[0][0].endswith("cat > " + C.ROUTE_IN_MEMORY))
        self.assertEqual({"env": {"ANTHROPIC_BASE_URL": "http://host.docker.internal:8641/x", "ANTHROPIC_AUTH_TOKEN": self.TOKEN}},
                         json.loads(said[0][1]))
        self.assertNotIn(self.TOKEN, repr(self.docker))
        for base, _, names in os.walk(os.path.join(BASE, "ssh")):
            for n in names:
                with open(os.path.join(base, n), encoding="utf-8") as f:
                    self.assertNotIn(self.TOKEN, f.read())

    def test_no_private_key_is_in_an_argument_or_on_the_containers_disk(self):
        container.up(self.m)
        self.assertNotIn("PRIVATE KEY", repr([a for a, _ in self.docker]) + repr([c for c, _ in self.sent]))
        self.assertEqual([C.MEMORY + "/back"], [c.split("cat > ")[1] for c, i in self.sent if "PRIVATE KEY" in (i or "")])
        run = next(a for a, _ in self.docker if a[0] == "run")
        self.assertIn("127.0.0.1:2299:22", run)

    def test_down_takes_the_container_and_the_sshd_however_far_up_came(self):
        """A machine whose rig was never put in, one that answers nothing, and one that will not stop."""
        there = {"box": True, "home": True, "deaf": False}

        def docker(m, *args, check=True, stdin=None, timeout=120):
            self.docker.append((args, stdin))
            if args[0] == "inspect":
                return "true"
            if there["deaf"]:
                raise subprocess.TimeoutExpired("docker", 1)
            if args[0] == "rm" and not there.get("stuck"):
                there["box"] = False
            if args[:2] == ("volume", "rm"):
                there["home"] = False
            return container.name(m) if args[0] == "ps" and there["box"] or args[:2] == ("volume", "ls") and there["home"] else ""

        def unanswered(command, **_):
            raise RuntimeError("ssh: no route")
        with mock.patch.object(container, "docker", docker), mock.patch.object(rig.C, "machines", lambda: {"a": 1, "b": self.m}), \
                mock.patch.object(C, "stop", lambda root, name, wait=10: self.docker.append((("ended", name), None)) or "gone"), \
                mock.patch.object(rig.subprocess, "run"):
            down = lambda wipe=False: rig.down([self.m], wipe)["rig-l"]  # noqa: E731
            self.assertEqual({"sshd": "gone", "container": "gone", "home": "kept"}, down())
            self.assertIn(("ended", "sshd"), [a for a, _ in self.docker])
            there.update(box=True)
            self.m.sh = unanswered
            got = down(wipe=True)
            self.assertEqual(("gone", "gone", 1), (got["container"], got["home"], len(got["failed"])))
            self.assertIn("no route", got["failed"][0])
            there.update(box=True, stuck=True)
            self.assertEqual("the container", down()["failed"][-1])
            with mock.patch.object(C, "stop", lambda root, name, wait=10: "process 5 could not be looked at"):
                self.assertIn("the rig's sshd (process 5 could not be looked at)", down()["failed"])
            there.update(deaf=True)
            got = down()
            self.assertEqual("gone", got["sshd"])
            self.assertIn("timed out", got["failed"][-1])

    def test_ssh_finds_both_ways(self):
        container.up(self.m)
        there = os.path.join(BASE, "there")
        with open(there, "w", encoding="utf-8") as f:
            f.write(next(i for c, i in self.sent if c.endswith("ssh/config")))
        for config, alias, host, port in ((os.path.join(BASE, "ssh", "config"), "rig-l", "127.0.0.1", 2299),
                                          (there, "rig-a", "host.docker.internal", 2223)):
            out = subprocess.run(["ssh", "-F", config, "-G", alias], capture_output=True, text=True, check=True).stdout
            for line in ("hostname " + host, "port %d" % port, "hostkeyalias " + alias, "stricthostkeychecking true"):
                self.assertIn(line + "\n", out)
        self.assertEqual(["/usr/bin/ssh", "-F", os.path.join(BASE, "ssh", "config")], C.ssh())

    def test_the_image_and_its_first_program_agree_with_what_runs_them(self):
        with open(os.path.join(HERE, "move_live", "linux", "Dockerfile"), encoding="utf-8") as f:
            image = f.read()
        with open(os.path.join(HERE, "move_live", "linux", "machine.sh"), encoding="utf-8") as f:
            first = f.read()
        container.build(self.m)
        built = next(a for a, _ in self.docker if a[0] == "build")
        self.assertEqual(set(re.findall(r"^ARG (\w+)$", image, re.M)), {x.split("=")[0] for x in built if x.startswith("RIG_")})
        self.assertEqual(set(re.findall(r"\$\{?(RIG_\w+)", first)), {x.split("=")[0] for x in container.run_args(self.m) if x.startswith("RIG_")})
        subprocess.run(["sh", "-n", os.path.join(HERE, "move_live", "linux", "machine.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
