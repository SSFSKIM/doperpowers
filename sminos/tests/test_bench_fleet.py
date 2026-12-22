#!/usr/bin/env python3
"""The fleet benchmark's own parts (bench_fleet.py, fleet_session.py): what
a window's figures are made of, whose a launch is, the stand-in session's
inbox, its Task Board read and its ctl, and the sweep that leaves nothing
of a run behind. The benchmark itself is run by hand (its docstring)."""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench_fleet as F  # noqa: E402


STATUS = {"v": 1, "seq": 3, "open": {"count": 0, "blocking": 0}, "mine": [], "board": None}


def fig(cpu=0.0, child=0.0, csw=0, wakeups=0, rss=0, threads=1, fds=3, **watch):
    return {"cpu": cpu, "child_cpu": child, "csw": csw, "wakeups": wakeups, "rss": rss, "threads": threads,
            "fds": fds, **watch}


class Figures(unittest.TestCase):
    def test_deltas_over_the_window_per_role(self):
        before = {1: ("uplink", fig(cpu=10.0, csw=100, wakeups=50)), 2: ("bridges", fig(cpu=1.0, csw=10)),
                  3: ("bridges", fig(cpu=2.0, csw=20))}
        after = {1: ("uplink", fig(cpu=13.0, csw=400, wakeups=80, rss=2**20, kqueues=1)),
                 2: ("bridges", fig(cpu=1.5, csw=30)), 3: ("bridges", fig(cpu=2.5, csw=40))}
        f = F.window_figures(before, after, 10.0)
        self.assertAlmostEqual(f["uplink"]["cpu"], 30.0)        # 3 CPU-s in 10 s: 30 % of a core
        self.assertAlmostEqual(f["uplink"]["csw"], 30.0)
        self.assertAlmostEqual(f["uplink"]["wakeups"], 3.0)
        self.assertEqual(f["uplink"]["watch"], {"kqueues": 1})
        self.assertAlmostEqual(f["bridges"]["cpu"], 10.0)
        self.assertEqual(f["bridges"]["procs"], 2)

    def test_a_process_at_one_end_only_counts_but_adds_no_delta(self):
        before = {1: ("uplink", fig(cpu=5.0))}
        after = {2: ("uplink", fig(cpu=99.0, rss=10))}
        f = F.window_figures(before, after, 10.0)
        self.assertEqual(f["uplink"]["procs"], 1)
        self.assertEqual(f["uplink"]["cpu"], 0.0)
        self.assertEqual(f["uplink"]["rss"], 10)

    def test_a_pid_reused_by_another_role_adds_no_delta(self):
        f = F.window_figures({1: ("bridges", fig(cpu=1.0))}, {1: ("mods", fig(cpu=4.0))}, 1.0)
        self.assertEqual(f["mods"]["cpu"], 0.0)

    def test_the_mods_cost_is_the_stand_ins_reaped_children(self):
        f = F.window_figures({1: ("stand-ins", fig(cpu=1.0, child=2.0)), 2: ("daemon run", fig(cpu=0, child=0))},
                             {1: ("stand-ins", fig(cpu=1.5, child=3.0)), 2: ("daemon run", fig(cpu=1.0, child=0.5))},
                             10.0)
        s = F.summarize(f, ["mods", "mods", "other"], 10.0)
        self.assertEqual(s["mods"]["wakeups"], 0.0)
        self.assertAlmostEqual(s["mods"]["cpu"], 10.0)            # 1 CPU-s of reaped `task status` runs
        self.assertAlmostEqual(s["daemon run"]["cpu"], 15.0)      # its own and its reaped children's
        self.assertAlmostEqual(s["mods"]["launches"], 0.2)
        self.assertAlmostEqual(s["sminos"]["cpu"], 25.0)          # the stand-ins' own CPU is not sminos's
        self.assertAlmostEqual(s["sminos"]["launches"], 0.3)


class Launches(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "launches.log")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_rows_since_an_offset_and_a_torn_line_left_for_later(self):
        with open(self.path, "w") as f:
            f.write("P: 10 1 python3 sminos.py task status\nS:mods 11 10 ps\nP: 12 1 pyth")
        rows, off = F.launches_since(self.path, 0)
        self.assertEqual(rows, [("P", 10, 1, "python3 sminos.py task status", ""), ("S", 11, 10, "ps", "mods")])
        with open(self.path, "a") as f:
            f.write("on3 sminos.py bridge --session x\n")
        rows, off2 = F.launches_since(self.path, off)
        self.assertEqual(rows, [("P", 12, 1, "python3 sminos.py bridge --session x", "")])
        self.assertEqual(F.launches_since(self.path, off2), ([], off2))

    def test_a_launchers_nested_helper_takes_the_role_its_tree_was_started_under(self):
        # `$(dirname "$(readlink -f "$0")")`: readlink's parent is a subshell no row names.
        rows = [("S", 41, 77, "readlink", "mods"), ("S", 42, 40, "dirname", "mods"),
                ("P", 40, 6, "/x/sminos_cli.py task status", "mods"), ("S", 43, 99, "git", "cli")]
        self.assertEqual(F.launch_roles(rows, {6: "stand-ins"}), ["mods", "mods", "mods", "cli"])

    def test_a_launchers_helpers_are_the_launch_they_become(self):
        roles = {6: "stand-ins"}
        rows = [("S", 40, 40, "readlink"), ("S", 41, 40, "dirname"), ("P", 40, 6, "/x/sminos_cli.py task status"),
                ("S", 50, 1, "ps")]
        self.assertEqual(F.launch_roles(rows, roles), ["mods", "mods", "mods", "other"])

    def test_whose_launch(self):
        roles = {5: "daemon run", 6: "stand-ins", 7: "uplink"}
        self.assertEqual(F.launch_role(("P", 1, 6, "python3 sminos_cli.py task status"), roles), "mods")
        self.assertEqual(F.launch_role(("S", 1, 5, "ps"), roles), "daemon run")
        self.assertEqual(F.launch_role(("S", 1, 7, "git"), roles), "uplink")
        self.assertEqual(F.launch_role(("P", 1, 99, "python3 sminos_cli.py bridge --session s"), roles), "bridges")
        self.assertEqual(F.launch_role(("P", 1, 99, "python3 sminos.py daemon census"), roles), "other")


class StatusShape(unittest.TestCase):
    def test_what_statusOf_takes(self):
        import fleet_session as S
        self.assertTrue(S.status_ok(STATUS))
        self.assertTrue(S.status_ok({**STATUS, "board": {"url": "http://x"}}))
        for bad in ({}, {**STATUS, "v": 2}, {**STATUS, "seq": -1}, {**STATUS, "seq": True},
                    {**STATUS, "open": {"count": 0}}, {**STATUS, "mine": {}}, {**STATUS, "board": {"url": 3}}):
            self.assertFalse(S.status_ok(bad), bad)


class Processes(unittest.TestCase):
    def test_roles_by_command(self):
        self.assertEqual(F.role(1, "python3 sminos.py daemon uplink", {}), "uplink")
        self.assertEqual(F.role(1, "python3 sminos_cli.py bridge --session abc", {}), "bridges")
        self.assertEqual(F.role(1, "python3 -I fleet_session.py {}", {}), "stand-ins")
        self.assertEqual(F.role(1, "python3 sminos_cli.py task status --session x --json", {}), "mods")
        self.assertEqual(F.role(1, "anything", {1: "daemon run"}), "daemon run")

    def test_descendants(self):
        table = {1: (0, 1, ""), 2: (1, 1, ""), 3: (2, 1, ""), 4: (9, 4, "")}
        self.assertEqual(F.descendants(table, [1]), {1, 2, 3})

    def test_this_platforms_figures_of_a_live_process(self):
        probe = F.sampler()
        s0 = probe.sample(os.getpid())
        t = time.process_time()
        while time.process_time() - t < 0.2:
            pass
        s1 = probe.sample(os.getpid())
        self.assertGreater(s1["cpu"] - s0["cpu"], 0.1)
        self.assertGreaterEqual(s1["threads"], 1)
        self.assertGreater(s1["rss"], 1 << 20)
        self.assertGreater(s1["fds"], 0)
        self.assertIsNone(probe.sample(2 ** 22 + 12345))   # no such process

    def test_a_logged_pid_is_the_runs_only_while_it_runs_what_it_logged_since_the_run(self):
        table = {10: (1, 10, "/usr/bin/python3 /run/scripts/sminos_cli.py task status"),
                 11: (1, 11, "/usr/bin/python3 /cache/sminos/1.95/scripts/sminos_cli.py bridge --session s"),
                 12: (1, 12, "/bin/ps -A")}
        age = {10: 5, 11: 5, 12: 5}
        since = time.time() - 60
        self.assertTrue(F.owned(("P", 10, 1, "/run/scripts/sminos_cli.py task status"), table, age, since))
        self.assertFalse(F.owned(("P", 11, 1, "/run/scripts/sminos_cli.py bridge"), table, age, since))   # reused
        self.assertFalse(F.owned(("S", 12, 1, "ps"), table, age, since))   # a shim's command: never by name
        self.assertFalse(F.owned(("P", 10, 1, "/run/scripts/sminos_cli.py"), table, {10: 600}, since))  # older
        self.assertFalse(F.owned(("P", 13, 1, "/run/scripts/sminos_cli.py"), table, age, since))        # gone

    def test_the_sweep_kills_the_group_and_says_none_is_left(self):
        p = subprocess.Popen(["sleep", "60"], process_group=0)
        q = subprocess.Popen(["sleep", "60"], process_group=p.pid)
        self.assertEqual(F.sweep(p.pid, None), [])
        for x in (p, q):
            x.wait(5)
            self.assertIsNotNone(x.returncode)


class StandIn(unittest.TestCase):
    """fleet_session.py against a stand-in CLI: its bridge refused (no hello),
    its Task Board read at the start, a frame's marker on its inbox, a block."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir="/tmp")
        cli = os.path.join(self.dir, "cli")
        with open(cli, "w") as f:
            f.write('#!/bin/sh\necho "$*" >> "%s/calls"\ncase "$1" in task) echo \'%s\';; esac\n'
                    % (self.dir, json.dumps(STATUS)))
        os.chmod(cli, 0o755)
        self.c = {"cli": cli, "session": "5f0c2a1e-6b7d-4c3e-9a8f-0123456789ab", "cwd": self.dir,
                  "inbox": os.path.join(self.dir, "in.sock"), "ctl": os.path.join(self.dir, "ctl.sock"),
                  "go": os.path.join(self.dir, "go"), "delay": 0, "env": os.path.join(self.dir, "env.json"),
                  "home": self.dir, "log": os.path.join(self.dir, "log.jsonl")}
        with open(self.c["env"], "w") as f:
            json.dump({"PATH": os.environ["PATH"]}, f)
        self.p = subprocess.Popen([sys.executable, os.path.join(HERE, "fleet_session.py"), json.dumps(self.c)])

    def tearDown(self):
        self.p.send_signal(signal.SIGTERM)
        self.p.wait(10)
        shutil.rmtree(self.dir)

    def log(self, ev, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with open(self.c["log"]) as f:
                    rows = [json.loads(line) for line in f]
                got = [r for r in rows if r["ev"] == ev]
                if got:
                    return got
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        return []

    def frame(self, text):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(self.c["inbox"])
        s.sendall((json.dumps({"type": "user", "message": {"content": text}}) + "\n").encode())
        s.shutdown(socket.SHUT_WR)
        try:
            s.recv(10)
        except OSError:
            pass
        s.close()

    def ctl(self, req):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(self.c["ctl"])
        s.sendall(json.dumps(req).encode())
        out = json.loads(s.recv(1000).decode())
        s.close()
        return out

    def test_nothing_starts_before_the_go_then_the_bridge_and_the_first_read(self):
        deadline = time.time() + 5
        while not os.path.exists(self.c["inbox"]) and time.time() < deadline:
            time.sleep(0.02)
        time.sleep(0.6)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "calls")))
        open(self.c["go"], "w").close()
        self.assertEqual(self.log("bridge")[0]["ok"], False)      # the stand-in CLI says no hello
        task = self.log("task")[0]
        self.assertTrue(task["ok"])
        with open(os.path.join(self.dir, "calls")) as f:
            calls = f.read().splitlines()
        self.assertEqual(calls, ["bridge --session %s" % self.c["session"],
                                 "task status --session %s --json" % self.c["session"]])

    def test_the_inbox_logs_a_frames_marker_and_a_block_holds_it(self):
        deadline = time.time() + 5
        while not os.path.exists(self.c["ctl"]) and time.time() < deadline:
            time.sleep(0.02)
        self.frame("hello FLEET-0123456789abcdef there")
        self.assertEqual(self.log("inbox")[0]["marker"], "FLEET-0123456789abcdef")
        self.assertEqual(self.ctl({"op": "block"}), {"ok": True})
        t = time.time()
        self.frame("blocked FLEET-00000000aaaaaaaa")              # into the backlog: the sender waits its timeout
        self.assertGreater(time.time() - t, 4)
        self.assertEqual(len(self.log("inbox")), 1)
        self.assertEqual(self.ctl({"op": "unblock"}), {"ok": True})
        deadline = time.time() + 5
        while len(self.log("inbox")) < 2 and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.log("inbox")[1]["marker"], "FLEET-00000000aaaaaaaa")


class WaiterHook(unittest.TestCase):
    """The overflow scenario's reach into M1's waiter: its inject datagram, as the waiter's listener reads it."""

    def test_the_inject_datagram_reaches_a_listener_and_none_is_no_error(self):
        sys.path.insert(0, os.path.join(HERE, "..", "skills", "sminos", "scripts"))
        import sminos_poke as poke
        root = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, root)
        run = type("R", (), {"env": type("E", (), {"sh": root})()})()
        self.assertFalse(F.inject(run, "overflow"), "no daemon/poke/: nobody took it")
        lst = poke.Listener("run", root=root)
        self.addCleanup(lst.close)
        self.assertTrue(F.inject(run, "drop-pokes", 30))
        time.sleep(0.05)
        self.assertEqual(lst.receive(), [{"v": 1, "kind": "inject", "what": "drop-pokes", "seconds": 30}])
        self.assertEqual(F.writer_file(run, "p1", "s1"),
                         os.path.join(root, "projects", "p1", "log", F.B.MACHINE + ".s1.jsonl"))


class MachineWatch(unittest.TestCase):
    """The machine is watched for the run's whole length (the spec's
    Acceptance preamble): a run started under the bar can still take the load
    from 27 to 86 under memory pressure."""

    def setUp(self):
        self.load, self.swap = 1.0, 0.5
        self.saved = F.os.getloadavg, F.swap_free
        F.os.getloadavg = lambda: (self.load, 0.0, 0.0)
        F.swap_free = lambda: self.swap

    def tearDown(self):
        F.os.getloadavg, F.swap_free = self.saved

    def test_under_both_bars_nothing(self):
        self.assertIsNone(F.over_bars(20.0, 0.15))

    def test_the_load_above_the_bar(self):
        self.load = 86.0
        self.assertIn("86.0", F.over_bars(20.0, 0.15))

    def test_swap_nearly_full(self):
        self.swap = 0.12
        self.assertIn("swap", F.over_bars(20.0, 0.15))

    def test_no_swap_reading_is_no_abort(self):
        self.swap = None
        self.assertIsNone(F.over_bars(20.0, 0.15))

    def test_the_watch_signals_this_process_once_and_says_why(self):
        got = []
        old = signal.signal(signal.SIGUSR1, lambda *_: got.append(1))
        try:
            w = F.Watch(20.0, 0.15, every=0.05, sig=signal.SIGUSR1)
            w.start()
            time.sleep(0.2)
            self.assertEqual(got, [])
            self.load = 50.0
            w.join(2.0)
            self.assertFalse(w.is_alive())
            self.assertIn("50.0", w.why)
            self.assertEqual(got, [1])
        finally:
            signal.signal(signal.SIGUSR1, old)

    def test_this_machines_swap_reads_as_a_fraction_or_none(self):
        F.swap_free = self.saved[1]
        got = F.swap_free()
        self.assertTrue(got is None or 0.0 <= got <= 1.0, got)


class Deliver(unittest.TestCase):
    """The deliver scenario's parts: the machine's project counts scaled, the
    writer helper's append where the daemon reads it, arrivals matched by
    marker and recipient, CPU per change net of the quiet window."""

    def test_project_counts_scale_to_the_total_and_1000_is_the_fleet(self):
        full = F.fleet_projects(1000)
        self.assertEqual(full, {k: F.FLEET[k] for k in ("rooted", "followed", "retired", "local")})
        small = F.fleet_projects(100)
        self.assertEqual(sum(small.values()) + 2, 100)
        self.assertEqual(small["rooted"], 10)

    def test_arrivals_are_the_recipients_first_frame_of_each_marker(self):
        rows = [{"ev": "inbox", "sid": "r", "marker": "FLEET-aa", "at": 5.0},
                {"ev": "inbox", "sid": "other", "marker": "FLEET-bb", "at": 6.0},
                {"ev": "inbox", "sid": "r", "marker": "FLEET-aa", "at": 7.0},
                {"ev": "bridge", "sid": "r", "marker": "FLEET-bb", "at": 8.0},
                {"ev": "inbox", "sid": "r", "marker": "FLEET-cc", "at": 9.0}]
        self.assertEqual(F.arrivals(rows, "r", ["FLEET-aa", "FLEET-bb"]), {"FLEET-aa": 5.0})

    def test_cpu_per_change_is_net_of_the_quiet_window_scaled_to_the_same_length(self):
        active = {"window": 20.0, "figures": {"daemon run": {"cpu": 15.0}}}     # 3 CPU-s
        before = {"window": 10.0, "figures": {"daemon run": {"cpu": 2.0}}}     # 0.2 CPU-s in 10 s
        after = {"window": 30.0, "figures": {"daemon run": {"cpu": 8.0}}}      # 2.4 CPU-s in 30 s
        got = F.cpu_per_change(active, [before, after], "daemon run", 20)     # their mean rate, 5 %: 1 CPU-s in 20
        self.assertAlmostEqual(got["active_s"], 3.0)
        self.assertAlmostEqual(got["quiet_s"], 1.0)
        self.assertAlmostEqual(got["ms_per_change"], 100.0)
        self.assertIsNone(F.cpu_per_change(active, [before], "uplink", 0)["ms_per_change"])

    def test_the_writer_appends_an_addressed_say_under_the_senders_writer(self):
        root = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, root)
        sh, pid = os.path.join(root, "s"), "0b0e5c1e-0000-4000-8000-000000000001"
        os.makedirs(os.path.join(sh, "projects", pid, "log"))
        with open(os.path.join(sh, "projects", pid, "project.json"), "w") as f:
            json.dump({"project": pid, "name": "p", "remote": "", "root": ""}, f)
        scripts = os.path.join(HERE, "..", "skills", "sminos", "scripts")
        env = {"PATH": os.environ["PATH"], "HOME": root, "SMINOS_HOME": sh, "DAEMON_HOST": F.B.MACHINE}
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "bench_fleet.py"), "_writer", scripts], env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        sender, recipient = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
        t = time.time()
        out, _ = p.communicate(json.dumps({"project": pid, "sender": sender, "from": "a", "to": recipient,
                                           "alias": "b", "text": "FLEET-0123456789abcdef hi"}) + "\n", timeout=60)
        got = json.loads(out)
        self.assertEqual(got["writer"], "%s/%s" % (F.B.MACHINE, sender), got)
        self.assertLess(abs(got["ts"] - t), 5)
        with open(os.path.join(sh, "projects", pid, "log", "%s.%s.jsonl" % (F.B.MACHINE, sender))) as f:
            e = json.loads(f.read().splitlines()[-1])
        self.assertEqual((e["kind"], e["session"], e["to"]), ("say", sender, [{"session": recipient, "alias": "b"}]))


if __name__ == "__main__":
    unittest.main()
