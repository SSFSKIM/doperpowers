"""The pool's runner against a stand-in coordinator: real runners, supervisors, git and commands on this machine."""

import contextlib
import http.client
import io
import json
import os
import pathlib
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

import pool_runner_standin as standin
from pool import wire
from pool.runner import gpu, install, launch, line, loop, machine, outputs, procs, record, workspace

HOG = "python3 -c 'x = bytearray(%d * 2**20); x[::4096] = b\"1\" * len(x[::4096]); import time; time.sleep(%s)'"


class Jobs(standin.Case):
    def run_job(self, job, command, commit, **more):
        self.c.grant(job, command, commit, **more)
        return self.c.over(job)

    def test_a_job_and_its_workspace(self):
        c, m = self.c, self.machine()
        one = c.state({".gitignore": "build/\n", "a": "1", "tool": "#!/bin/sh\necho tool", "old": "x", "sub/b": "2"})
        first = self.run_job(1, "pwd; cat ../a b; ../tool; mkdir ../build; echo tree > ../build/t; echo stray > ../stray; echo bad > ../a; "
                             "git add -A; rm -r ../.git/objects; env | grep -E '^(DEVCLOUD_(JOB|CORES|GB)|CARGO_BUILD_JOBS|MINE)=' | sort; exit 3",
                             one, cwd="sub", env={"MINE": "yes"}, needs={"cores": 2.5, "gb": 0.3})
        self.assertEqual((first["end"]["exit"], first["end"]["signal"], first["end"]["why"]), (3, None, "exit"))
        self.assertEqual(c.states[(1, 1)][0], "preparing")
        tree = m.home / "ws/ws1/project"
        self.assertEqual(c.log(1), f"{tree}/sub\n12tool\nCARGO_BUILD_JOBS=2\nDEVCLOUD_CORES=2\nDEVCLOUD_GB=0.3\nDEVCLOUD_JOB=1\nMINE=yes\n")
        self.assertEqual(first["workspace"], {"id": "ws1", "fresh": True, "from": None})
        two = c.state({".gitignore": "build/\n", "a": "1", "tool": "#!/bin/sh\necho tool", "new": "y", "sub": "a file now"}, base=one)
        kept = (tree / "tool").stat().st_mtime_ns
        second = self.run_job(2, "LC_ALL=C ls -A; cat a build/t sub; git rev-parse HEAD; git status --short", two, base=one)
        self.assertEqual(c.log(2), f".git\n.gitignore\na\nbuild\nnew\nsub\ntool\n1tree\na file now{one}\nA  new\nD  old\nA  sub\nD  sub/b\n")
        self.assertEqual(second["workspace"], {"id": "ws1", "fresh": False, "from": 1})
        self.assertEqual((tree / "tool").stat().st_mtime_ns, kept, "an unchanged file was written")
        self.assertEqual(c.sources[1]["have"], [one])
        c.until(lambda: c.spaces and not c.spaces[0]["busy"], "the workspace to be free")
        self.assertEqual(c.spaces, [{"id": "ws1", "busy": False, "project": "test/project", "worktree": "w", "commit": two, "job": 2, "attempt": 1}])

    def test_a_broken_workspace_is_made_anew(self):
        c, m = self.c, self.machine()
        commit = c.state({".gitignore": "build\n", "a": "1"})
        self.run_job(1, "mkdir -p stray/deep; touch build stray/deep/x; chmod 555 stray/deep stray", commit)
        self.assertEqual((self.run_job(2, "ls", commit)["workspace"]["fresh"], c.log(2)), (False, "a\nbuild\n"))
        c.until(lambda: not c.spaces[0]["busy"], "the workspace to be free")
        (m.home / "ws/ws1/.index/index").write_bytes(b"not an index")
        self.assertEqual((self.run_job(3, "ls", commit)["workspace"], c.log(3)), ({"id": "ws1", "fresh": True, "from": None}, "a\n"))

    def test_two_jobs_of_a_worktree_and_a_continuation(self):
        c = self.c
        self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, "echo 1 > mark; while [ ! -e go ]; do sleep 0.05; done", commit)
        c.reached(1, "running")
        self.assertEqual(self.run_job(2, "echo 2 > mark; echo changed > a", commit)["workspace"]["id"], "ws2")
        c.reserved = ["ws2"]
        third = self.run_job(3, "pwd", commit)
        self.assertEqual(third["workspace"]["id"], "ws3", "a workspace that is waited for was taken")
        going_on = self.run_job(4, "cat mark a", commit, **{"in": 2}, workspace="ws2")
        self.assertEqual((c.log(4), going_on["workspace"]), ("2\nchanged\n", {"id": "ws2", "fresh": False, "from": 2}))
        late = self.run_job(5, "true", commit, **{"in": 2}, workspace="ws2")
        self.assertEqual((late["state"], late["job_fault"]), ("refused", True))
        self.assertIn("job 2 left", late["why"])
        named = self.run_job(6, "true", commit, workspace="ws1")
        self.assertEqual((named["state"], named["job_fault"]), ("refused", False))

    def test_outputs(self):
        c, m = self.c, self.machine()
        commit = c.state({".gitignore": "build/\n", "devenv/pool.toml": 'outputs = ["build/always", "build/never"]\n'})
        made = self.run_job(1, "mkdir -p build/dir/deep; printf '#!/bin/sh\\necho ran\\n' > build/bin; chmod 755 build/bin; ln -s bin build/link; "
                            "echo d > build/dir/deep/f; echo a > build/always; echo late > build/late", commit,
                            out=["build/bin", "build/link", "build/dir/", "build/none", "../x"])
        self.assertEqual(made["outputs"], ["build/always", "build/bin", "build/dir/", "build/link"])
        self.assertEqual(sorted(made["not_kept"]), ["../x", "build/none"])
        serve, key = c.facts["serve"], wire.digest(c.token)

        def get(path, ticket=None, **headers):
            at = urllib.parse.urlsplit(serve)
            line = http.client.HTTPConnection(at.hostname, at.port)
            self.addCleanup(line.close)
            line.request("GET", f"/out/1-1/{path}", headers={"X-Ticket": ticket or wire.ticket(key, f"1-1/{path}", int(time.time()) + 60), **headers})
            answer = line.getresponse()
            return answer.status, answer.headers, answer.read()
        status, headers, body = get("build/bin")
        self.assertEqual((status, headers["X-Mode"], body), (200, "755", b"#!/bin/sh\necho ran\n"))
        status, headers, body = get("build/dir")
        self.assertEqual((headers["Content-Type"], tarfile.open(fileobj=io.BytesIO(body)).getnames()), ("application/x-tar", [".", "./deep", "./deep/f"]))
        self.assertEqual(get("build/bin", wire.ticket(key, "1-1/build/dir", int(time.time()) + 60))[0], 403)
        self.assertEqual(get("build/bin", wire.ticket(key, "1-1/build/bin", int(time.time()) - 1))[0], 403)
        self.assertEqual([get(p)[0] for p in ("build/none", "../began", "../../../id", "")], [404] * 4)
        # another machine's job runs the very bytes, whatever later jobs do to the workspace
        self.run_job(2, "echo other > build/bin; rm -r build/dir", commit, workspace="ws1")
        self.assertEqual(get("build/bin")[2], b"#!/bin/sh\necho ran\n")
        c.grants.clear()
        m.kill()
        m.start()
        heard = len(c.reports)
        c.until(lambda: len(c.reports) > heard, "the runner again")
        serve = c.facts["serve"]
        n = self.machine("other")
        c.until(lambda: c.facts["serve"] != serve, "the other runner")
        there = (n.home / "store/id").read_text()
        ticket = [{"job": 1, "attempt": 1, "path": p, "url": f"{serve}/out/1-1/{p}",
                   "ticket": wire.ticket(key, f"1-1/{p}", int(time.time()) + 60)} for p in ("build/bin", "build/dir")]
        c.grant(3, "build/bin; cat build/dir/deep/f", commit, incarnation=f"{machine.boot_id()}/{there}",
                inputs=[*ticket, {"job": 1, "attempt": 1, "path": None}])
        self.assertEqual((c.over(3)["end"]["exit"], c.log(3)), (0, "ran\nd\n"))
        # an output named after its job ended: had while the workspace is as the job left it, and not after
        c.keeps = [{"job": 2, "attempt": 1, "path": "build/late"}, {"job": 1, "attempt": 1, "path": "build/late"}]
        c.change()
        c.until(lambda: c.attempts[(2, 1)]["outputs"] == ["build/always", "build/late"], "a late output")
        self.assertIn("used since", c.until(lambda: c.attempts[(1, 1)]["not_kept"].get("build/late"), "a refusal"))
        # the other machine has had these files: the next job there does not wait for the first machine again
        m.kill()
        c.grant(4, "echo more >> build/dir/deep/f; cat build/dir/deep/f", commit, incarnation=f"{machine.boot_id()}/{there}", inputs=ticket)
        self.assertEqual((c.over(4)["end"]["exit"], c.log(4)), (0, "d\nmore\n"))
        c.grant(5, "cat build/dir/deep/f", commit, incarnation=f"{machine.boot_id()}/{there}", inputs=ticket)
        self.assertEqual((c.over(5)["end"]["exit"], c.log(5)), (0, "d\n"))

    def test_where_the_machine_keeps_its_own_line_that_says_when_a_job_begins(self):
        c, at = self.c, self.base
        m = self.machine(name="mac", line=f"""echo $$ > "${{DEVCLOUD_LINE_TURN%/*}}/pid"; echo "waiting: 2 ahead"; until [ -e {at}/open-${{DEVCLOUD_LINE_NAME#*: }} ]; do sleep .1; done
                                              echo $DEVCLOUD_LINE_MINUTES $DEVCLOUD_LINE_CORES $DEVCLOUD_LINE_GB $DEVCLOUD_LINE_GPU $DEVCLOUD_LINE_ALONE $DEVCLOUD_LINE_SINCE > {at}/asked
                                              touch "$DEVCLOUD_LINE_TURN"; exec cat""")
        commit, more = c.state({"a": "1"}), dict(limit_s=90, by="s#1", submitted=1234.5)
        for job in (1, 2, 3):
            c.grant(job, f"echo {job}; sleep {job // 2 * 60}", commit, name=f"j{job}", **more)
        for job in (1, 2, 3):
            c.until(lambda: (job, 1) in c.attempts and c.attempts[(job, 1)]["doing"] == "waits in the line of mac: waiting: 2 ahead", "that it waits")
        self.assertTrue(c.facts["line"])
        self.assertFalse(list(m.home.glob("ws/ws*")))           # what waits takes no disk
        def place(job):
            return int((m.attempts / f"{job}-1" / "pid").read_text())
        first = place(1)
        c.stop(3)
        self.assertEqual(c.over(3)["state"], "refused")
        c.until(lambda: not self.alive(place(3)), "that it left the line")
        m.kill()
        m.start()
        (at / "open-j1").touch()
        done = c.over(1)
        self.assertEqual((done["end"]["exit"], c.log(1), place(1), (at / "asked").read_text()), (0, "1\n", first, "1.5 1 0.3 0 0 1234\n"))
        self.assertGreater(done["turn"], 0)
        c.until(lambda: not self.alive(first), "that it left the line")
        (at / "open-j2").touch()
        c.reached(2, "running")
        os.kill(place(2), signal.SIGTERM)       # somebody took its place: nothing of it may run beside the next
        self.assertEqual(c.over(2)["end"]["why"], "limit")
        # With the runner gone the place is given back all the same, and one that is asked for too late is not taken.
        (at / "open-j5").touch()
        c.grant(5, "sleep 3", commit, name="j5", **more)
        c.reached(5, "running")
        m.kill()
        until = time.monotonic() + 15
        while self.alive(place(5)) and time.monotonic() < until:
            time.sleep(.1)
        self.assertFalse(self.alive(place(5)))
        there = line.Place(m.attempts / "5-1")
        there.take(f"touch {at}/late", dict(limit_s=9, command="", needs=dict(cores=1, gb=1)))
        c.until(lambda: not there.kept, "that it leaves")
        self.assertFalse((at / "late").exists())
        m.start()
        self.assertEqual(c.over(5)["end"]["exit"], 0)
        # Nor does it stay taken when what holds it is killed.
        (at / "open-j6").touch()
        c.grant(6, "sleep 60", commit, name="j6", **more)
        c.reached(6, "running")
        os.kill(int(subprocess.run(["ps", "-o", "ppid=", "-p", str(place(6))], capture_output=True, text=True).stdout), signal.SIGKILL)
        self.assertEqual(c.over(6)["end"]["why"], "limit")
        c.until(lambda: not self.alive(place(6)), "that the place is free")
        self.assertEqual(self.run_job(4, "true", commit)["job_fault"], True)         # without a limit

    def test_refused(self):
        c = self.c
        self.machine(rule=f"test ! -e {self.base}/closed || {{ echo a timed run is on; exit 1; }}")
        commit = c.state({"a": "1"})
        self.run_job(1, "true", commit)
        for job, more, why, fault in [
                (2, {"generation": -1}, "earlier generation", False), (3, {"incarnation": "x/y"}, "restarted", False),
                (4, {"needs": {"gb": 9999}}, "9999 GB", True), (5, {"cwd": "../.."}, "not below", True),
                (6, {"inputs": [{"job": 9, "attempt": 1, "path": "x", "url": c.url + "/out/9-1/x", "ticket": "t"}]}, "cannot be had", False)]:
            refused = self.run_job(job, f"touch {self.base}/ran", commit, **more)
            self.assertEqual((refused["state"], refused["job_fault"]), ("refused", fault), refused)
            self.assertIn(why, refused["why"])
        unknown = self.run_job(7, "true", "0" * 40)
        self.assertEqual((unknown["state"], unknown["job_fault"]), ("refused", True))
        bad = c.state({"devenv/pool.toml": "wrap = 3\n"})
        self.assertIn("pool.toml", self.run_job(8, "true", bad)["why"])
        (self.base / "closed").touch()
        self.assertEqual(self.run_job(9, "true", commit)["why"], "a timed run is on")
        c.until(lambda: not c.now["open"] and c.now["why"] == "a timed run is on" and c.now["ruled"], "the rule in a report")
        c.stop(10)
        self.assertEqual(c.over(10)["state"], "refused")
        c.grant(10, f"touch {self.base}/ran", commit)       # the grant arrives after its stop
        (self.base / "closed").unlink()
        self.run_job(11, "true", commit)
        self.assertFalse((self.base / "ran").exists())

    def test_stopped(self):
        c, m = self.c, self.machine()
        commit = c.state({"a": "1"})
        c.source_waits = threading.Event()
        c.grant(1, f"touch {self.base}/ran", commit)
        c.until(lambda: c.sources, "the source to be asked for")
        c.stop(1)
        self.assertEqual(c.over(1)["why"], "stopped before the command was started")
        c.source_waits.set()
        c.source_waits = None
        c.grant(2, "trap 'echo asked; exit 5' TERM; echo up; while :; do sleep 0.1; done", commit)
        c.until(lambda: c.log(2), "output")
        m.kill()             # the stop comes while the runner is away
        c.stop(2)
        m.start()
        end = c.over(2)["end"]
        self.assertEqual((end["why"], end["exit"], c.log(2)[-6:]), ("cancelled", 5, "asked\n"))
        c.grant(3, "trap '' TERM; echo up; while :; do sleep 0.1; done", commit)
        c.until(lambda: c.log(3), "output")
        c.stop(3)
        end = c.over(3)["end"]
        self.assertEqual((end["why"], end["signal"]), ("cancelled", 9))
        self.assertFalse((self.base / "ran").exists())
        limited = self.run_job(4, "sleep 60", commit, limit_s=0.5)["end"]
        self.assertEqual((limited["why"], limited["signal"]), ("limit", 15))
        self.assertLess(limited["ended"] - limited["began"], 5)

    def test_a_new_generation(self):
        c, m = self.c, self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, "echo up; while [ ! -e go ]; do sleep 0.05; done", commit)
        c.reached(1, "running")
        c.source_waits = threading.Event()
        c.grant(2, "true", c.state({"a": "2"}))
        c.until(lambda: len(c.sources) == 2, "the second source to be asked for")
        with c.changed:       # a coordinator that restored an older record knows neither
            c.generation, c.grants, c.attempts, c.logs, told = 5, {}, {}, {}, len(c.reports)
        c.change()
        full = c.until(lambda: next((r for r in c.reports[told:] if r["generation"] == 5 and r["full"]), None), "a full report")
        self.assertEqual([(a["job"], a["state"], a["grant"]["submission"]["command"]) for a in full["attempts"]],
                         [(1, "running", "echo up; while [ ! -e go ]; do sleep 0.05; done"), (2, "refused", "true")])
        c.source_waits.set()
        c.source_waits = None
        (m.home / "ws/ws1/project/go").touch()
        self.assertEqual((c.over(1)["end"]["exit"], c.log(1)), (0, "up\n"))
        c.generation = 4       # one that is not the newest is not listened to
        c.grant(3, "true", commit)
        time.sleep(0.5)
        self.assertNotIn((3, 1), c.attempts)
        self.assertEqual((m.home / "store/generation").read_text(), "5")

    def test_the_coordinator_is_away(self):
        c, m = self.c, self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, "for i in 1 2 3 4 5 6; do echo $i; sleep 0.2; done; exit 4", commit)
        c.until(lambda: c.log(1), "output")
        c.away = True
        c.change()
        c.until(lambda: (m.attempts / "1-1/kept.json").exists(), "the job to end without it")
        c.logs[(1, 1)] = b""       # and it lost the log
        c.away = False
        self.assertEqual((c.over(1)["end"]["exit"], c.log(1)), (4, "1\n2\n3\n4\n5\n6\n"))
        c.until(lambda: (m.attempts / "1-1/acked").exists(), "the end to be acknowledged")
        with c.changed:       # an ended attempt whose log a restored coordinator lacks
            c.generation, c.logs[(1, 1)] = 2, b""
        c.change()
        c.until(lambda: c.log(1) == "1\n2\n3\n4\n5\n6\n", "the log again")

    def test_memory(self):
        c = self.c
        self.machine()
        commit = c.state({"a": "1"})
        c.grant(1, HOG % (150, 5) + "; echo neighbour done", commit, needs={"gb": 0.5})
        c.reached(1, "running")
        over = self.run_job(2, HOG % (900, 60) + " & sleep 60; echo not reached", commit, needs={"gb": 0.3})["end"]
        self.assertEqual((over["why"], over["peak_gb"] >= 0.3), ("memory", True), over)
        self.assertLess(over["ended"] - over["began"], 10)
        neighbour = c.over(1)["end"]
        self.assertEqual((neighbour["exit"], c.log(1)), (0, "neighbour done\n"))
        self.assertGreater(neighbour["peak_gb"], 0.14)
        self.assertLess(neighbour["peak_gb"], 0.4)

    def test_memory_that_is_gone_on_the_machine_is_not_the_jobs_overrun(self):
        """The job keeps to its figure, and a bound around it and others is reached."""
        if not self.systemd:
            self.skipTest("a bound that is around the job needs its unit")
        c, m = self.c, self.machine()
        c.grant(1, HOG % (300, 60) + " & sleep 60; echo not reached", c.state({"a": "1"}), needs={"gb": 2})
        c.reached(1, "running")
        unit = launch.unit((m.home / "store/id").read_text().strip(), "1-1")
        standin.subprocess.run(["systemctl", "--user", "set-property", "--runtime", unit, "MemoryMax=150M", "MemorySwapMax=0"], check=True)
        over = c.over(1)["end"]
        self.assertEqual((over["why"], over["peak_gb"] < 1), ("machine-memory", True), over)

    def test_beyond_its_claim_while_there_is_memory(self):
        if not self.systemd:
            self.skipTest("only a control group's bound can be moved")
        self.machine()
        # Near its claim for a while, so that it is seen there and its bound moved, then beyond it, and there for a while: it is
        # measured less often where measuring is slow (Supervisor.watch).
        grows = ("python3 -c 'import time; held = []\ntake = lambda n: held.extend(bytearray(10 << 20) for _ in range(n))\n"
                 "take(17); time.sleep(5); take(23); time.sleep(4)'")
        end = self.run_job(1, grows, self.c.state({"a": "1"}), needs={"gb": 0.25})["end"]
        self.assertEqual((end["exit"], end["peak_gb"] > 0.35), (0, True), end)

    def test_a_bound_the_runner_drew_below_the_jobs_limit(self):
        if not self.systemd:
            self.skipTest("only a control group's bound can be moved")
        c, m = self.c, self.machine()
        c.grant(1, "sleep 3; " + HOG % (300, 60) + " & sleep 60; echo not reached", c.state({"a": "1"}), needs={"gb": 2})
        c.reached(1, "running")
        c.until(lambda: list(m.home.rglob("box.json")), "the job's control group")
        group = json.loads(next(m.home.rglob("box.json")).read_text())["group"]
        m.kill()                # which would draw it anew
        (pathlib.Path(group) / "memory.max").write_text(str(150 << 20))
        time.sleep(4)
        m.start()
        over = c.over(1)["end"]
        self.assertEqual((over["why"], over["peak_gb"] < 1), ("room", True), over)

    def test_what_the_pool_says_of_a_checkout_that_says_nothing(self):
        c = self.c
        self.machine()
        toml = '[env]\nWHO = "the pool"\n'
        c.grant(1, "echo $WHO", c.state({"a": "1"}))
        c.over(1)
        for job, files, want in ((2, {"a": "1"}, "the pool"), (3, {"devenv/pool.toml": '[env]\nWHO = "the checkout"\n'}, "the checkout")):
            commit = c.state(files)
            with c.changed:
                c.grant(job, "echo $WHO", commit)
                c.grants[(job, 1)]["pool_toml"] = toml
            c.over(job)
            self.assertEqual(c.log(job), want + "\n")

    def test_a_card(self):
        """nvidia-smi and the kernel's log are stand-ins here: a card whose programs are the pids in a file."""
        c, m, tools = self.c, self.machine(start=False), self.base / "tools"
        tools.mkdir()
        (tools / "pids").touch()
        (tools / "nvidia-smi").write_text(f"""#!/bin/sh
            [ "$1" = -q ] || exit 1
            echo '<l><gpu><product_name>Card</product_name><fb_memory_usage><total>24576 MiB</total><used>6144 MiB</used></fb_memory_usage>
              <utilization><gpu_util>40 %</gpu_util></utilization><processes>'
            for p in $(cat {tools}/pids); do echo "<process_info><pid>$p</pid><used_memory>5120 MiB</used_memory></process_info>"; done
            echo '</processes></gpu></l>'""")
        (tools / "journalctl").write_text(f"#!/bin/sh\n[ $2 = -n ] && exec echo a line\nexec tail -f -n 0 {tools}/kernel\n")
        (tools / "kernel").touch()
        for name in ("nvidia-smi", "journalctl"):
            (tools / name).chmod(0o755)
        m.env["PATH"] = f"{tools}:{m.env['PATH']}"
        m.start()
        c.incarnation()
        self.assertEqual(c.facts["gpus"], [{"index": 0, "name": "Card", "gb": 24.0}])
        commit = c.state({"a": "1"})
        c.grant(1, f"echo $CUDA_VISIBLE_DEVICES $CUDA_DEVICE_ORDER $MINE; echo $$ >> {tools}/pids; sleep 60", commit, gpu=0,
                needs={"gpu": True, "gpu_gb": 6}, env={"CUDA_VISIBLE_DEVICES": "3", "CUDA_DEVICE_ORDER": "FASTEST_FIRST", "MINE": "yes"})
        use = c.until(lambda: (a := c.attempts.get((1, 1))) and a["use"] and a["use"]["gpu_gb"] and a["use"], "the card's use")
        self.assertEqual((use["gpu"], use["gpu_gb"], c.now["gpus"]), (0.4, 5.0, [{"index": 0, "use": 0.4, "used_gb": 6.0, "pool_gb": 5.0}]))
        c.grant(2, "true", commit, gpu=0, needs={"gpu": True, "gpu_gb": 18})         # 17 are left
        c.until(lambda: (2, 1) in c.attempts and c.attempts[(2, 1)]["doing"] == "waiting for graphics memory", "that it waits")
        c.stop(2)
        self.assertEqual(c.over(2)["state"], "refused")
        c.grant(3, "sleep 1; echo fine", commit, gpu=0, needs={"gpu": True, "gpu_gb": 6})
        c.reached(3, "running")
        with open(tools / "kernel", "a") as f:
            f.write(f"NVRM: Xid (PCI:0000:00:03): 109, pid={(tools / 'pids').read_text().strip()}, name=exe, channel 0x00000021, "
                    "errorString CTX SWITCH TIMEOUT, Info 0x1bc01f\n")
        end = c.over(1)["end"]
        self.assertEqual((end["why"], end["gpu_gb"], c.log(1)), ("gpu-fault", 5.0, "0 PCI_BUS_ID yes\n"))
        self.assertEqual((c.over(3)["end"]["why"], c.log(3)), ("exit", "fine\n"))
        # 18 GB are free. What may still take more than that and gets no memory runs again, where it may and where its own words say so.
        for job, claims, again, says, ends in ((4, 20, True, "VK_ERROR_OUT_OF_DEVICE_MEMORY", ("room", True)), (5, 20, True, "wrong picture", ("exit", True)),
                                               (6, 12, True, "out of memory", ("exit", False))):
            c.grant(job, f"echo {says}; exit 3", commit, gpu=0, needs={"gpu": True, "gpu_gb": claims}, reserve_gpu_gb=2, again=again)
            end = c.over(job)["end"]
            self.assertEqual((end["why"], end["gpu_short"], end["exit"]), (*ends, 3), job)

    def test_nothing_is_left(self):
        c = self.c
        self.machine()
        pids = self.base / "pids"
        (self.base / "daemon.py").write_text(
            "import os, sys, time\n"
            "if os.fork(): os._exit(0)\n"
            "os.setsid()\n"
            "if os.fork(): os._exit(0)\n"
            "os.chdir('/')\n"
            f"open({str(pids)!r}, 'a').write(f'{{os.getpid()}}\\n')\n"
            "time.sleep(300)\n")
        end = self.run_job(1, f"python3 {self.base}/daemon.py; sleep 300 & echo $! >> {pids}; (exec nohup sleep 300 >/dev/null 2>&1) & "
                           f"echo $! >> {pids}; while [ $(wc -l < {pids}) -lt 3 ]; do sleep 0.05; done", c.state({"a": "1"}))["end"]
        self.assertEqual(end["exit"], 0)
        self.assertEqual([p for p in map(int, pids.read_text().split()) if self.alive(p)], [])

    def test_prepared_wrapped_and_in_the_background(self):
        c = self.c
        self.machine()
        files = {".gitignore": "deps\n", "lock": "1", "tools/env": "#!/bin/sh\nWRAPPED=yes exec \"$@\"\n", "sub/x": "",
                 "devenv/pool.toml": 'wrap = "tools/env"\nprepare = "echo getting $(cat lock); cat lock > deps"\nprepare_on = ["lock"]\n'}
        commit = c.state(files)
        command = "echo $WRAPPED $(cat ../deps) $(ps -o nice= -p $$)"
        self.run_job(1, command, commit, cwd="sub", background=True)
        self.assertIn("getting 1\n", c.log(1))
        self.assertTrue(c.log(1).endswith("yes 1 19\n"), c.log(1))
        self.run_job(2, command, commit, cwd="sub")
        self.assertEqual(c.log(2), "yes 1 0\n")
        self.run_job(3, command, c.state({**files, "lock": "2"}), cwd="sub")
        self.assertIn("getting 2\nyes 2 0\n", c.log(3))
        failed = self.run_job(4, "echo not reached", c.state({**files, "devenv/pool.toml": 'prepare = "exit 9"\n'}))
        self.assertEqual((failed["end"]["exit"], "not reached" in c.log(4)), (9, False))

    def test_the_machine_is_kept_awake_and_its_queue_held(self):
        c, hooks, lock = self.c, self.base / "hooks", self.base / "queue.lock"
        held = open(lock, "a")
        standin_fcntl(held)
        m = self.machine(awake=[f"echo on >> {hooks}", f"echo off >> {hooks}"], lock=str(lock))
        commit = c.state({"a": "1"})
        if self.systemd:      # there a unit holds it (install.py)
            holder = standin.subprocess.Popen([standin.sys.executable, "-m", "pool.runner.hold", str(m.home)], cwd=launch.APP)
            self.addCleanup(holder.wait)
            self.addCleanup(holder.kill)
        else:
            self.addCleanup(self.end_holder, m)
        self.assertIn("is not held yet", self.run_job(1, "true", commit)["why"])
        held.close()          # the older queue's job is over
        c.until(lambda: record.locked(m.home / "holding"), "the lock")
        self.assertEqual(self.run_job(2, "true", commit)["state"], "ended")
        m.kill()
        self.assertTrue(record.locked(lock), "the lock was let go while the runner restarts")
        c.until(lambda: hooks.read_text().endswith("on\noff\n") or m.process.poll() is not None, "the hooks")

    def test_another_lock_for_the_older_queue(self):
        """A changed `lock` is taken when nothing runs here, and until then nothing starts."""
        c, one, two = self.c, self.base / "one.lock", self.base / "two.lock"
        m = self.machine(lock=str(one))
        config = json.loads(m.config.read_text())
        self.addCleanup(self.end_holder, m)

        def holds():
            if self.systemd and not record.locked(m.home / "holder"):
                holder = standin.subprocess.Popen([standin.sys.executable, "-m", "pool.runner.hold", str(m.home)], cwd=launch.APP)
                self.addCleanup(holder.wait)
                self.addCleanup(holder.kill)
        holds()
        commit = c.state({"a": "1"})
        c.until(lambda: c.now and c.now["open"], "the machine to open")
        c.grant(1, f"while [ ! -e {self.base}/go ]; do sleep 0.05; done", commit)
        c.reached(1, "running")

        def change(**more):
            m.kill()
            m.config.write_text(json.dumps({k: v for k, v in {**config, **more}.items() if v}))
            c.now = {}
            m.start()
        change(lock=str(two))
        c.until(lambda: c.now and "another one now" in c.now["why"], "the reason")
        self.assertFalse(c.now["open"])
        self.assertIn("another one now", self.run_job(2, "true", commit)["why"])
        self.assertEqual((record.locked(one), record.locked(two)), (True, False))
        (self.base / "go").touch()
        c.over(1)
        c.until(lambda: c.now["open"], "the machine to open again")
        self.assertEqual((record.locked(one), record.locked(two)), (False, True))
        self.assertEqual(self.run_job(3, "true", commit)["state"], "ended")
        two.unlink()             # another file at the same path is another lock
        two.touch()
        c.until(lambda: record.locked(two) and c.now["open"], "the lock that is there now")
        change(lock=None)
        c.until(lambda: c.now.get("open"), "the machine to open without a lock")
        # The holder begins anew to find that there is nothing to hold (hold.py), and is `holder` once more until it has.
        c.until(lambda: not record.locked(two) and not record.locked(m.home / "holder"), "the holder's end")

    def test_the_machine_is_kept_awake_by_a_file(self):
        c, file = self.c, self.base / "watched/dir/pool"
        m = self.machine(awake=str(file))
        c.incarnation()
        self.assertFalse(self.held(file))
        commit = c.state({"a": "1"})
        c.source_waits = threading.Event()
        c.grant(1, f"while [ ! -e {self.base}/go ]; do sleep 0.05; done", commit)
        c.until(lambda: self.held(file), "the file to be held from the grant on")
        c.source_waits.set()
        c.source_waits = None
        c.reached(1, "running")
        m.kill()
        c.until(lambda: self.held(file), "the job's own supervisor to hold it")
        file.unlink()
        m.start()
        c.until(lambda: self.held(file), "the file that is there now")
        (self.base / "go").touch()
        c.over(1)
        c.until(lambda: not self.held(file), "the file to be let go")

    def test_the_machines_people_are_told(self):
        said = self.base / "said"
        self.machine(claim={"take": f"echo taken >> {said}; exit 3"})
        self.c.until(lambda: said.exists() and said.read_text() == "taken\n", "the claim")

    def held(self, path):
        import fcntl
        if not path.exists():
            return False
        with open(path) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except BlockingIOError:
                return True

    def test_a_session_in_the_checkout_is_nobodys_job(self):
        """A process that somebody left there by hand while the job ran, whose parent is gone, goes on."""
        c, m = self.c, self.machine()
        c.grant(1, f"while [ ! -e {self.base}/go ]; do sleep 0.05; done", c.state({"a": "1"}))
        c.reached(1, "running")
        said = standin.subprocess.run([standin.sys.executable, "-c", "import os, sys, time\n"
                                       "if os.fork(): os._exit(0)\n"
                                       "os.setsid()\nprint(os.getpid(), flush=True)\nos.closerange(0, 3)\ntime.sleep(300)"],
                                      cwd=m.home / "ws/ws1/project", capture_output=True, text=True)
        pid = int(said.stdout)
        self.addCleanup(lambda: self.alive(pid) and os.kill(pid, 9))
        time.sleep(0.6)
        (self.base / "go").touch()
        c.over(1)
        self.assertTrue(self.alive(pid), "somebody else's process was ended with the job")

    def test_links_out_of_a_checkout_and_out_of_the_outputs(self):
        c, m, shared = self.c, self.machine(), self.base / "shared"
        (shared / "bin").mkdir(parents=True)
        (shared / "bin/theirs").write_text("theirs")
        (shared / "x").write_text("x")
        before = (shared / "x").stat().st_ino
        commit = c.state({".gitignore": "build\nd\n"})
        made = self.run_job(1, f"mkdir -p build/bin d; echo mine > build/bin/mine; ln -s {shared} d/link", commit,
                            out=["build/bin", "d", "d/link/x"])
        self.assertEqual((made["outputs"], list(made["not_kept"]), (shared / "x").stat().st_ino), (["build/bin", "d"], ["d/link/x"], before))
        self.run_job(2, f"rm -rf build; ln -s {shared} build", commit, workspace="ws1")
        url = f"{c.facts['serve']}/out/1-1/build/bin"
        key = wire.digest(c.token)
        for job, source in ((3, 1), (4, 9)):          # copied from here, and fetched from its worker as anybody's
            refused = self.run_job(job, "true", commit, workspace="ws1", inputs=[
                {"job": source, "attempt": 1, "path": "build/bin", "url": url, "ticket": wire.ticket(key, "1-1/build/bin", int(time.time()) + 60)}])
            self.assertEqual((refused["state"], refused["job_fault"], sorted(p.name for p in (shared / "bin").iterdir())),
                             ("refused", True, ["theirs"]), refused)
            self.assertIn("leads out", refused["why"])
        self.assertEqual(sorted(p.name for p in shared.iterdir()), ["bin", "x"])
        self.run_job(5, f"cd ..; rm -rf project; ln -s {shared} project", commit, workspace="ws1")     # the checkout itself
        self.assertEqual(self.run_job(6, "ls -A", commit, workspace="ws1")["state"], "ended")
        self.assertEqual((sorted(p.name for p in shared.iterdir()), c.log(6)), (["bin", "x"], ".git\n.gitignore\n"))

    def test_any_name_is_an_output_s_or_a_file_s(self):
        c = self.c
        self.machine()
        commit = c.state({".gitignore": "out\n", ".new-tool": "tracked", ".old-dir/x": "tracked"})
        made = self.run_job(1, "mkdir -p out/ro/sub; for i in .new-tool tool .new-out; do echo $i > out/$i; done; echo f > out/ro/sub/f; "
                            "chmod 555 out/ro/sub out/ro; echo a > tool; mkdir dir; echo b > dir/b", commit,
                            out=["out/.new-tool", "out/tool", "out/ro", "out/.new-out", "out", "tool", "dir"])
        self.assertEqual((made["outputs"], made["not_kept"]), (sorted(["out/.new-tool", "out/tool", "out/ro", "out/.new-out", "out", "tool", "dir"]), {}))
        self.assertEqual(self.run_job(2, "cat .new-tool .old-dir/x tool dir/b out/.new-tool out/tool out/ro/sub/f; ls -ld out/ro | cut -c1-10; chmod -R u+w out/ro",
                                      commit, workspace="ws1", inputs=[{"job": 1, "attempt": 1, "path": p, "url": "", "ticket": ""}
                                                                       for p in ("tool", "dir", "out/ro", "out/tool", "out/.new-tool")])["end"]["exit"], 0)
        self.assertEqual(c.log(2), "trackedtrackeda\nb\n.new-tool\ntool\nf\ndr-xr-xr-x\n")

    def test_a_continuation_takes_no_copies(self):
        c = self.c
        self.machine()
        commit = c.state({"a": "1"})
        self.run_job(1, "echo other > x", commit, out=["x"])
        c.reserved = ["ws2"]
        c.grant(2, "echo mine > x; sleep 1", commit, worktree="v")
        c.over(2)
        two = self.c.attempts[(2, 1)]["workspace"]["id"]
        for job, more in ((3, {"inputs": [{"job": 1, "attempt": 1, "path": "x", "url": "", "ticket": ""}]}), (4, {"after": [{"job": 1, "path": "x"}]})):
            refused = self.run_job(job, "true", commit, **{"in": 2}, workspace=two, **more)
            self.assertEqual((refused["state"], refused["job_fault"]), ("refused", True))
        self.run_job(5, "cat x", commit, **{"in": 2}, workspace=two, after=[{"job": 1, "path": None}])
        self.assertEqual(c.log(5), "mine\n")

    def test_an_output_of_a_forgotten_job(self):
        c = self.c
        self.machine()
        c.incarnation()
        c.keeps = [{"job": 77, "attempt": 2, "path": "x"}, {"job": 77, "attempt": 2, "path": "y"}]
        c.change()
        said = c.until(lambda: c.strangers, "an answer")[0]
        self.assertEqual((said["job"], said["attempt"], sorted(said["not_kept"]), len(said)), (77, 2, ["x", "y"], 3))
        self.assertIn("7 days", said["not_kept"]["x"])
        time.sleep(0.5)
        c.change()
        time.sleep(0.5)
        self.assertEqual(len(c.strangers), 1, "said again although nothing else was asked")

    def test_a_repository_with_long_names(self):
        c = self.c
        self.machine()
        standin.shutil.rmtree(c.repo / ".git")
        c.git("init", "-q", "--object-format=sha256")
        one = c.state({"a": "1", "b/c": "2"})
        self.assertEqual(len(one), 64)
        self.assertEqual(self.run_job(1, "cat a; git status --short; git rev-parse HEAD; git log --oneline | wc -l", one).get("why"), "")
        self.assertEqual(c.log(1).split(), ["1" + one, "1"])
        two = c.state({"a": "3"}, base=one)
        self.run_job(2, "cat a; ls; git status --short", two, base=one)
        self.assertEqual(c.log(2), "3a\nM  a\nD  b/c\n")

    def test_files_arrive_as_they_were(self):
        """A source state holds the bytes of the disk it was taken from; the repository's attributes are not applied again."""
        c = self.c
        self.machine()
        (c.repo / ".git/info").mkdir(exist_ok=True)
        (c.repo / ".git/info/attributes").write_text("* !filter !text !eol !crlf !ident !working-tree-encoding\n")
        commit = c.state({".gitattributes": "*.bat eol=crlf\n*.id ident\n*.wide working-tree-encoding=UTF-16\n*.lfs filter=nothing\n",
                          "a.bat": "one\n", "b.id": "$Id$\n", "c.wide": "\u00e9", "d.lfs": "x", "e.bat": "two\r\n"})
        self.assertEqual(self.run_job(1, "cat a.bat b.id c.wide d.lfs e.bat | od -An -tx1 | tr -d ' \\n'; touch *; git status --short", commit)["state"], "ended")
        self.assertEqual(c.log(1), "one\n$Id$\n\u00e9xtwo\r\n".encode().hex())

    def test_the_address_is_free_only_later(self):
        c = self.c
        with standin_port() as taken:
            self.machine(serve=f"127.0.0.1:{taken.getsockname()[1]}")
            c.incarnation()
            self.assertIsNone(c.facts["serve"])
            port = taken.getsockname()[1]
        self.assertEqual(c.until(lambda: c.facts["serve"], "outputs to be served"), f"http://127.0.0.1:{port}")
        self.assertGreater(c.now["disk_wanted_gb"], 0)

    def test_a_directory_of_its_own(self):
        c, m, job = self.c, self.machine(), 900000 + int.from_bytes(os.urandom(3), "big")
        theirs = self.base / "theirs"
        theirs.mkdir()
        pathlib.Path(f"/tmp/dcp-{job + 1}-1").symlink_to(theirs)
        self.addCleanup(pathlib.Path(f"/tmp/dcp-{job + 1}-1").unlink)
        commit = c.state({"devenv/pool.toml": '[env]\nWHERE = "$DEVCLOUD_RUNTIME/s:$DEVCLOUD_CORES:$DEVCLOUD_GB:$DEVCLOUD_GPU:$PATH:$HOMES"\nHOME2 = "$HOME"\n'
                                              'OVER = "repository"\nDEVCLOUD_CORES = "99"\n'})
        self.assertEqual(self.run_job(job, "echo $DEVCLOUD_RUNTIME; echo $TMPDIR; ls -ld $TMPDIR | cut -c1-10; touch $TMPDIR/x; "
                                      "mkdir -m 500 $TMPDIR/y; echo $WHERE; [ \"$HOME2\" = \"$HOME\" ] && echo $OVER",
                                      commit, env={"OVER": "submission", "DEVCLOUD_RUNTIME": "/"}, needs={"cores": 2})["end"]["exit"], 0)
        path = f"/tmp/dcp-{job}-1"
        self.assertEqual(c.log(job), f"{path}\n{path}\ndrwx------\n{path}/s:2:0.3::$PATH:$HOMES\nsubmission\n")
        self.assertFalse(os.path.lexists(path))
        self.run_job(job + 1, "echo $TMPDIR; touch $TMPDIR/x", commit)
        self.assertRegex(c.log(job + 1), f"^/tmp/dcp-{job + 1}-1-.+")
        self.assertEqual((list(theirs.iterdir()), os.path.exists(c.log(job + 1).strip())), ([], False))
        refused = self.run_job(job + 2, "true", commit, needs={"gb": 9999})
        self.assertEqual(refused["state"], "refused")
        c.until(lambda: not os.path.lexists(f"/tmp/dcp-{job + 2}-1"), "its directory to go")        # after the refusal is told

    @unittest.skipUnless(procs.LINUX, "sync -f is Linux's")
    def test_a_build_tree_the_machine_went_down_on_is_not_built_on(self):
        c, m = self.c, self.machine()
        commit = c.state({"a": "1", ".gitignore": "build\n"})
        self.run_job(1, "echo made > build", commit)
        said = m.home / "ws/ws1/.ws.json"
        c.until(lambda: json.loads(said.read_text())["unsynced"] is None, "the files to be on the disk")
        self.run_job(2, "cat build", commit)
        self.assertEqual(c.log(2), "made\n")
        c.until(lambda: json.loads(said.read_text())["unsynced"] is None, "the files to be on the disk")
        m.kill()
        said.write_text(json.dumps({**json.loads(said.read_text()), "unsynced": "an earlier boot"}))
        m.start()
        self.assertEqual(self.run_job(3, "cat build", commit)["workspace"]["fresh"], True)
        self.assertNotIn("made", c.log(3))
        c.until(lambda: json.loads(said.read_text())["unsynced"] is None, "the files to be on the disk")
        m.kill()
        said.write_text(json.dumps({**json.loads(said.read_text()), "unsynced": "an earlier boot"}))
        m.start()
        refused = self.run_job(4, "true", commit, **{"in": 3})
        self.assertEqual((refused["state"], refused["job_fault"]), ("refused", True))
        self.assertIn("went down", refused["why"])

    def end_holder(self, m):
        with contextlib.suppress(OSError, ValueError):
            os.kill(int((m.home / "holder").read_text()), 9)


def standin_port():
    import socket
    return socket.create_server(("127.0.0.1", 0))


def standin_fcntl(f):
    import fcntl
    fcntl.flock(f, fcntl.LOCK_EX)


@unittest.skipUnless(launch.has_systemd(), "no systemd for this user here")
class JobsInUnits(Jobs):
    systemd = True

    def test_what_runs_stands_still_while_the_owner_needs_the_machine(self):
        c, at = self.c, self.base / "closed"
        self.machine(rule=f"test ! -e {at} || {{ echo a landing runs; exit 75; }}")
        ticks = self.base / "ticks"
        c.grant(1, f"for i in $(seq 100); do echo >>{ticks}; sleep .1; done", c.state({"a": "1"}), limit_s=16)
        c.until(ticks.exists, "the job")
        at.touch()
        c.until(lambda: c.now["why"] == "a landing runs", "the rule in a report")
        time.sleep(1)
        there = ticks.stat().st_size
        time.sleep(8)
        self.assertEqual((ticks.stat().st_size, c.now["open"]), (there, False))
        self.assertLess(there, 100)
        self.assertRegex(c.attempts[(1, 1)]["doing"], r"^stands still since \d\d:\d\d UTC: a landing runs$")
        at.unlink()
        c.until(lambda: not c.attempts[(1, 1)]["doing"], "that it goes on")
        end = c.over(1)["end"]
        self.assertEqual((end["why"], ticks.stat().st_size), ("exit", 100))
        # One that is cancelled meanwhile ends, and a runner that has no answer yet lets nothing go on.
        c.grant(2, f"touch {self.base}/two; sleep 60", c.state({"a": "1"}))
        c.until((self.base / "two").exists, "the second job")
        at.touch()
        c.until(lambda: not c.now["open"], "the rule in a report")
        time.sleep(1)
        c.stop(2)
        self.assertEqual(c.over(2)["end"]["why"], "cancelled")

    def test_what_has_hardly_begun_when_the_owner_needs_the_machine_for_long_runs_elsewhere(self):
        c, at = self.c, self.base / "closed"
        m = self.machine(rule=f"test ! -e {at} || {{ echo a landing runs; exit 75; }}")
        commit = c.state({"a": "1"})
        for job, elsewhere in ((1, True), (2, False)):
            c.grant(job, f"touch {self.base}/{job}; sleep 60", commit, again=True, elsewhere=elsewhere)
            c.until((self.base / str(job)).exists, "the job")
        at.touch()
        c.until(lambda: c.attempts[(1, 1)]["doing"] and c.attempts[(2, 1)]["doing"], "that they stand still")
        long_ago = time.time() - loop.STOOD_S
        os.utime(next(m.home.rglob("store/still")), (long_ago, long_ago))
        self.assertEqual(c.over(1)["end"]["why"], "still")
        self.assertEqual(c.attempts[(2, 1)]["state"], "running")


def begin(at, now):
    (at / "launch.json").write_text(json.dumps({"mark": "DEVCLOUD_ATTEMPT=nobody/", "root": str(at), "outputs": [], "workspace": "ws9"}))
    return record.begin(at, now)[0]


class Store(unittest.TestCase):
    """What a runner makes of a directory another one left, without starting anything."""

    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(standin.shutil.rmtree, self.base, ignore_errors=True)
        (self.base / "config.json").write_text(json.dumps({"coordinator": "http://127.0.0.1:9", "name": "m", "token": "t", "systemd": False}))

    def runner(self):
        r = loop.Runner(self.base / "config.json")
        self.addCleanup(r.alone.close)
        r.thread = mock.Mock()
        return r

    def grant(self, r, job, **more):
        return {"job": job, "attempt": 1, "generation": 1, "incarnation": r.incarnation, "workspace": None, "gpu": None, "inputs": [],
                "submission": {"project": "a/b", "worktree": "w", "command": "true", "needs": {"cores": 1, "gb": 1}, **more.pop("submission", {})}, **more}

    def test_after_a_boot(self):
        r = self.runner()
        r.take(self.grant(r, 1))
        r.take(self.grant(r, 2))
        begin(r.attempts_at / "2-1", 5.0).close()
        (r.attempts_at / "3-1").mkdir()                  # killed before the grant was written
        seq = r.next_seq()
        r.alone.close()
        with mock.patch.object(machine, "boot_id", lambda: "another-boot"):
            r = self.runner()
            r.load_attempts()
        self.assertEqual({call.args for call in r.thread.call_args_list}, {(r.live, r.attempts["1-1"]), (r.live, r.attempts["2-1"])})
        for a in r.attempts.values():
            r.live(a)
        self.assertEqual((r.attempts["1-1"].state, r.attempts["1-1"].job_fault), ("refused", False))
        self.assertIn("restarted", r.attempts["1-1"].why)
        self.assertEqual((r.attempts["2-1"].state, r.attempts["2-1"].end["why"], r.attempts["2-1"].end["began"]), ("ended", "interrupted", 5.0))
        self.assertGreater(r.next_seq(), seq)

    def test_a_supervisor_still_on_its_way(self):
        """The runner died after it had started one: the next runner prepares again, and must not do so under the command."""
        r = self.runner()
        r.take(self.grant(r, 1))
        w = r.spaces.make(self.grant(r, 1), None, 1)
        w.save(job=1, attempt=1, origin=None)
        r.alone.close()
        for late in (True, False):
            r = self.runner()
            launch_json = {"mark": "DEVCLOUD_ATTEMPT=nobody/", "root": "/nowhere", "outputs": [], "workspace": "ws1"}
            (r.attempts_at / "1-1/launch.json").write_text(json.dumps(launch_json))
            r.load_attempts()
            a = r.attempts["1-1"]
            self.assertEqual((a.state, r.spaces.all["ws1"].holder), ("preparing", "1-1"))
            if late:             # it comes after the next runner has looked: it finds nothing to run
                a.asked["commit"] = "0" * 40
                with mock.patch.object(r.repos, "ensure", side_effect=workspace.Stopped), self.assertRaises(workspace.Stopped):
                    r.prepare(a)
                self.assertIsNone(record.begin(a.at, 1))
                r.alone.close()
            else:                # it was quicker: it is taken up
                record.begin(a.at, 1)[0].close()
                with mock.patch.object(r.repos, "ensure", side_effect=AssertionError):
                    r.live(a)
                self.assertEqual((a.state, a.end["why"], r.spaces.all["ws1"].holder), ("ended", "interrupted", None))

    def test_a_refusal_and_a_start_exclude_each_other(self):
        at = self.base / "1-1"
        at.mkdir()
        (at / "launch.json").write_text("{\"a\": 1}")
        self.assertTrue(record.refuse(at, "no", False, 1))
        self.assertIsNone(record.begin(at, 2))
        at = self.base / "2-1"
        at.mkdir()
        self.assertIsNone(record.begin(at, 1), "begun with nothing to run")
        (at / "launch.json").write_text("{\"a\": 1}")
        self.assertTrue(record.withdraw(at))
        self.assertIsNone(record.begin(at, 1), "begun although it was withdrawn")
        with begin(at, 1):
            self.assertFalse(record.withdraw(at))
            self.assertTrue(record.locked(at / "began"))
            self.assertFalse(record.refuse(at, "no", False, 2))
            self.assertIsNone(record.begin(at, 2))
        self.assertFalse(record.locked(at / "began"))

    def test_the_final_check(self):
        r = self.runner()
        r.facts.update(gb=64.0, reserve_gb=4.0)
        r.cards = [{"index": 0, "gb": 24.0, "used_gb": 10.0}]

        def attempt(job, placed=True, gpu=None, **needs):
            r.take(self.grant(r, job, gpu=gpu, submission={"needs": {"cores": 1, "gb": 1, **needs}}))
            a = r.attempts[f"{job}-1"]
            a.placed = placed
            return a

        def why(a, free=60.0, disk=100.0):
            with mock.patch.object(machine, "free_gb", lambda: free), mock.patch.object(machine, "disk_free", lambda _: disk):
                return (r.no_room(a) or workspace.Refused("")).why
        big = attempt(1, gb=40)
        self.assertEqual(why(attempt(2, False, gb=20)), "")
        self.assertIn("40 of the 60 GB", why(attempt(3, False, gb=21)))
        self.assertIn("leaves 5.0 GB", why(attempt(4, False, gb=20), free=45.0))
        record.replace(big.at / "use.json", {"cores": 1, "gb": 38.0})
        self.assertEqual(why(attempt(5, False, gb=20), free=45.0), "")
        self.assertIn("disk", why(attempt(6, False), disk=1.0))
        self.assertIn("alone", why(attempt(7, False, alone=True)))
        on_card = attempt(8, gpu=0, gpu_gb=8.0)
        self.assertIn("6.0 GB are left on card 0", why(attempt(9, False, gpu=0, gpu_gb=7.0)))
        on_card.gpu_gb = 8.0
        self.assertEqual(why(attempt(10, False, gpu=0, gpu_gb=7.0)), "")
        self.assertEqual(why(attempt(11, False, gpu=0, gpu_gb=1.0, risky=True)), "")
        for job, claim, kept, fits in ((13, 20.0, 8.0, True), (14, 21.0, 8.0, False), (15, 6.0, 6.0, True)):      # 14 are left, and half of what it may still take stays free
            a = attempt(job, False, gpu=0, gpu_gb=claim)
            a.grant.update(reserve_gpu_gb=kept, again=True)
            self.assertEqual(not why(a), fits and job != 13, job)       # all of it stays free beside one that is not run again
            on_card.grant["again"] = True
            self.assertEqual(not why(a), fits, job)
            on_card.grant["again"] = False
        on_card.asked["needs"]["gpu_gb"] = 18.0      # it may take 10 more, which stay free
        on_card.grant["reserve_gpu_gb"] = 8.0
        self.assertEqual(why(attempt(16, False, gpu=0, gpu_gb=4.0)), "")
        self.assertIn("4.0 GB are left", why(attempt(17, False, gpu=0, gpu_gb=5.0)))
        self.assertIn("card 0 has 24", why(attempt(18, False, gpu=0, gpu_gb=25.0)))
        self.assertIn("does not answer", why(attempt(12, False, gpu=1, gpu_gb=1.0)))

    def test_a_job_that_is_ready_waits_a_while_for_the_card(self):
        r, now, free = self.runner(), [0.0], {"at": 60}
        r.look_at_cards = lambda: r.cards.__setitem__(0, {"index": 0, "gb": 24.0, "used_gb": 1.0 if now[0] >= free["at"] else 23.0})
        r.cards = [None]
        for job in (1, 2):
            r.take(self.grant(r, job, gpu=0, submission={"needs": {"cores": 1, "gb": 1, "gpu_gb": 8.0}}))
            a = r.attempts[f"{job}-1"]
            a.stopped = mock.Mock(is_set=lambda: False, wait=lambda s: now.__setitem__(0, now[0] + s))
            with mock.patch.object(loop.time, "monotonic", lambda: now[0]), mock.patch.object(machine, "free_gb", lambda: 60.0), \
                    mock.patch.object(machine, "disk_free", lambda _: 100.0):
                if job == 1:
                    r.check(a)
                    self.assertEqual((a.placed, now[0], a.doing), (True, 60.0, "waiting for graphics memory"))
                    free["at"] = 1000
                else:
                    with self.assertRaisesRegex(workspace.Refused, "no graphics memory"):
                        r.check(a)
                    self.assertGreater(now[0], 60 + loop.CARD_FREE_S - 1)

    def test_what_the_rule_said_last_holds_until_it_says_something_else(self):
        config, still = self.base / "config.json", self.base / "store/still"
        config.write_text(json.dumps({**json.loads(config.read_text()), "rule": f"exit $(cat {self.base}/answer)"}))
        for answer, stands in ((75, True), (1, False), (75, True)):
            (self.base / "answer").write_text(str(answer))
            r = self.runner()
            self.assertTrue(r.closed())
            self.assertEqual(still.exists(), stands)
            r.alone.close()
        r = self.runner()
        with mock.patch.object(loop.subprocess, "run", side_effect=loop.subprocess.TimeoutExpired("rule", 20)):
            self.assertIn("no answer", r.closed())
        self.assertTrue(still.exists())

    def test_a_part_of_a_machine(self):
        config = self.base / "config.json"
        config.write_text(json.dumps({**json.loads(config.read_text()), "reserve_gb": 1, "share": {"cores": 1, "gb": 2, "gpu_gb": 8, "jobs": 2}}))
        r = self.runner()
        r.cards = [{"index": 0, "name": "c", "gb": 24.0, "used_gb": 6.0, "use": .9, "others": True}]

        def seen():
            said = r.report(True)[0]
            return said["facts"]["gpus"][0]["gb"], said["now"]["gpus"][0]["used_gb"], said["now"]["gpus"][0]["use"]

        def attempt(job, placed=True, **needs):
            r.take(self.grant(r, job, gpu=0, submission={"needs": {"cores": 1, "gb": .5, "gpu_gb": 1.0, **needs}}))
            a = r.attempts[f"{job}-1"]
            a.placed = placed
            return a

        def why(a):
            with mock.patch.object(machine, "free_gb", lambda: 60.0), mock.patch.object(machine, "disk_free", lambda _: 99.0):
                return (r.no_room(a) or workspace.Refused("")).why
        self.assertEqual((r.facts["cores"], r.facts["gb"], seen()), (1, 3, (8, 0, 0)))
        r.part["limit_s"] = 600
        self.assertIn("--limit of 10m or less", why(attempt(8, placed=False)))
        del r.part["limit_s"]
        self.assertLessEqual(r.report(True)[0]["now"]["free_gb"], 3)
        hog = attempt(9)
        hog.state = "running"
        record.replace(hog.at / "use.json", {"cores": 1, "gb": 5})
        self.assertEqual(r.report(True)[0]["now"]["free_gb"], 0)
        hog.placed, hog.state = False, "ended"
        r.cards[0]["used_gb"] = 20.0         # the others have begun on the pool's part
        self.assertEqual(seen(), (8, 4.0, 0))
        r.cards[0]["used_gb"] = 6.0
        self.assertIn("only a part", why(attempt(1, False, alone=True)))
        attempt(2, gpu_gb=5.0)
        self.assertIn("3.0 GB are left", why(attempt(3, False, gpu_gb=4.0)))
        self.assertEqual(why(attempt(4, False)), "")
        attempt(5)
        self.assertIn("2 jobs at a time", why(attempt(6, False)))

    def test_room_is_made(self):
        r = self.runner()
        now, day = time.time(), 86400
        for job, age, outputs in ((1, 4, ["x"]), (2, 4, ["x"]), (3, 1, ["x"])):
            r.take(self.grant(r, job))
            a = r.attempts[f"{job}-1"]
            a.state, a.outputs, a.end = "ended", outputs, {"ended": now - age * day}
            (a.at / "out").mkdir()
            (a.at / "out/x").write_text("x")
        spaces = [r.spaces.make(self.grant(r, i), None, now - i) for i in range(1, 5)]
        spaces[3].holder = "1-1"                         # the least recently used is busy, the next is waited for
        r.wanting({"reserved": ["ws3"], "keep": [{"job": 2, "attempt": 1, "path": "x"}]})
        with mock.patch.object(machine, "disk_wanted", lambda _: 100.0):
            with mock.patch.object(machine, "disk_free", lambda _: 50 if "ws2" in r.spaces.all else 100):
                r.make_room()
            self.assertEqual([(a.at / "out/x").exists() for a in r.attempts.values()], [False, True, True])
            self.assertIn("kept until 20", r.attempts["1-1"].not_kept["x"])
            self.assertEqual(sorted(r.spaces.all), ["ws1", "ws3", "ws4"])
            with mock.patch.object(machine, "disk_free", lambda _: 0):
                r.make_room()
        self.assertEqual((sorted(r.spaces.all), sorted(p.name for p in (self.base / "ws").glob("ws*"))), (["ws3", "ws4"],) * 2)
        self.assertEqual(r.spaces.make(self.grant(r, 9), None, now).id, "ws5")

    def test_what_builds_will_still_take_of_the_disk_counts(self):
        r = self.runner()
        for gb in (2, 4, 6, 8, 10):
            r.growth.learn({"project": "a/b", "name": f"n{gb}", "needs": {}}, True, gb)
        jobs = []
        for job, name in enumerate(("n10", "new", "new"), 1):
            r.take(self.grant(r, job, submission={"name": name}))
            jobs.append(r.attempts[f"{job}-1"])
        idle, *spaces = [r.spaces.make(self.grant(r, i), None, i) for i in (9, 1, 2, 3)]
        with mock.patch.object(machine, "disk_wanted", lambda _: 20.0), mock.patch.object(machine, "disk_free", lambda _: 19.0 + 2 * (idle.id not in r.spaces.all)):
            for a, w in zip(jobs[:2], spaces):
                a.workspace, w.holder = w, a.key
                r.disk_for(a, w)
            self.assertEqual((round(r.coming(), 1), jobs[0].disk), (16.0, {"start": 0.0, "fresh": True, "want": 10}))     # its own name's, and the project's mean
            self.assertNotIn(idle.id, r.spaces.all)          # 19 less 16 is under a quarter of the 20
            with self.assertRaisesRegex(workspace.Refused, "21 GB are free, and the jobs here will probably take 22 more"):
                r.disk_for(jobs[2], spaces[2])
            with mock.patch.object(loop.growth, "taken", lambda *_: 9.0):
                self.assertTrue(r.measure(jobs[0]))
            self.assertEqual(jobs[0].coming, 1.0)
            with mock.patch.object(loop.growth, "taken", lambda *_: None):
                self.assertFalse(r.measure(jobs[0]))
                r.look_at_disk()
            jobs[0].state = "ended"
            self.assertEqual((jobs[0].coming, loop.Attempt(jobs[1].at).coming), (0.0, 6.0))
        self.assertEqual(loop.growth.Growth(r.growth.path).expect({"project": "a/b", "name": "x", "needs": {}}, True), 6.0)
        (self.base / "some").write_bytes(b"x" * 3_000_000)
        self.assertAlmostEqual(loop.growth.taken(self.base / "some", self.base / "none"), .003, places=3)

    def test_how_long_a_job_ran_before_it_stood_still(self):
        r, now = self.runner(), [10_000.0]
        r.take(self.grant(r, 1, elsewhere=True))
        a = r.attempts["1-1"]
        a.state = "running"
        (a.at / "began").write_text(json.dumps({"at": now[0]}))
        still = r.store / "still"
        with mock.patch.object(loop.time, "time", lambda: now[0]):
            for ran, stood, ends in ((60, 480, False), (200, 599, False), (30, 601, True)):
                now[0] += ran
                r.stand_still(True)
                os.utime(still, (now[0], now[0]))
                r.standing()
                now[0] += stood
                r.standing()
                self.assertEqual((a.at / "stop").exists(), ends)
                r.stand_still(False)
                r.standing()

    def test_a_disk_that_runs_full_ends_the_job_that_took_the_most(self):
        for sizes, ends in (((41, 3), "disk"), ((12, 3), "disk-room"), ((12,), None), ((41,), "disk"), ((.5, .4), None)):
            with self.subTest(sizes=sizes):
                r, jobs = self.runner(), []
                for i, gb in enumerate(sizes, 1):
                    r.take(self.grant(r, i))
                    a = r.attempts[f"{i}-1"]
                    a.workspace = r.spaces.make(self.grant(r, i), a.key, i)
                    r.disk_for(a, a.workspace)
                    a.state = "running"
                    jobs.append(a)
                size = {a.workspace.at: gb for a, gb in zip(jobs, sizes)}
                with mock.patch.object(loop.time, "sleep"), mock.patch.object(loop.growth, "taken", lambda at, _: size[at]), \
                        mock.patch.object(machine, "disk_wanted", lambda _: 60.0):
                    for free in (11, 9, 9):
                        with mock.patch.object(machine, "disk_free", lambda _: free):
                            r.watching_disk()
                        self.assertEqual((jobs[0].at / "stop").exists(), free == 9 and ends is not None)
                self.assertFalse(any((a.at / "stop").exists() for a in jobs[1:]))
                if ends:
                    self.assertEqual(((jobs[0].at / "stop").read_text(), record.read(jobs[0].at / "disk.json")["took"]), (ends, sizes[0]))
                r.alone.close()
                shutil.rmtree(r.store)
                shutil.rmtree(self.base / "ws")

    def test_a_tree_goes_where_what_is_still_to_go_leaves_too_little_free_for_jobs(self):
        r = self.runner()
        r.take(self.grant(r, 1))
        r.attempts["1-1"].to_go = 500 * 10**9
        r.spaces.make(self.grant(r, 2), None, 1)
        for free, left in ((60, ["ws1"]), (40, [])):
            with mock.patch.object(machine, "disk_wanted", lambda _: 100.0), mock.patch.object(machine, "disk_free", lambda _: free):
                r.make_room()
            self.assertEqual(sorted(r.spaces.all), left)

    def test_what_was_sent_away_goes_without_waiting_for_the_housekeeping(self):
        r = self.runner()
        a = self.ended(r, 1, ["x"])
        a.acked, a.outputs, a.moved = True, [], time.monotonic() - wire.TICKET_S - 61
        with mock.patch.object(loop.time, "sleep", side_effect=SystemExit), self.assertRaises(SystemExit):
            r.clearing()        # in a thread of its own
        self.assertFalse((a.at / "out").exists())

    def ended(self, r, job, outputs=(), log=b""):
        r.take(self.grant(r, job))
        a = r.attempts[f"{job}-1"]
        begin(a.at, 1).close()
        for path in outputs:
            (a.at / "out").mkdir(exist_ok=True)
            (a.at / "out" / path).write_text(path)
        (a.at / "log").write_bytes(log)
        wire.write_durably(a.at / "end.json", {"exit": 0, "why": "exit", "began": 1, "ended": time.time(), "log_bytes": len(log)})
        wire.write_durably(a.at / "kept.json", {"outputs": list(outputs), "not_kept": {}})
        a.state, a.end, a.outputs, a.told = "ended", record.read(a.at / "end.json"), list(outputs), a.version
        return a

    def again(self, r):
        r.alone.close()
        r = self.runner()
        r.load_attempts()
        return r

    def later(self, days):
        now = time.time() + days * 86400
        return mock.patch.object(loop.time, "time", lambda: now)

    def test_a_record_goes_as_a_whole(self):
        """The runner dies while it deletes the record of a job long over: what is left must not look like one to start."""
        r = self.runner()
        a = self.ended(r, 1)
        r.settle({"acked": [[1, 1]]})

        def dies(at):
            for name in ("began", "kept.json", "end.json", "launch.json"):
                (at / name).unlink(missing_ok=True)
            raise KeyboardInterrupt
        with self.later(8), mock.patch.object(loop.outputs, "delete", dies), self.assertRaises(KeyboardInterrupt):
            r.forget()
        r = self.again(r)
        self.assertEqual(r.attempts, {})
        self.assertFalse(a.at.exists())

    def test_the_end_of_outputs_is_told(self):
        r = self.runner()
        a = self.ended(r, 1, ["x"])
        r.settle({"acked": [[1, 1]]})
        with self.later(8):
            r.forget()
            self.assertEqual((a.outputs, list(a.not_kept), a.not_kept["x"][:12]), ([], ["x"], "kept until 2"))
            r.forget()
            self.assertIn("1-1", r.attempts, "forgotten before it was told")
            self.assertEqual(r.report(False)[0]["attempts"][0]["not_kept"], a.not_kept)
            a.told = a.version
            r.forget()
        self.assertEqual(r.attempts, {})

    def test_an_acknowledgement_is_one_generation_s(self):
        r = self.runner()
        self.ended(r, 1, log=b"log")
        self.ended(r, 2, log=b"log")
        r.settle({"acked": [[1, 1], [2, 1]]})
        r = self.again(r)
        self.assertEqual([a.acked for a in r.attempts.values()], [True, True])
        r.settle({"gaps": [{"job": 1, "attempt": 1, "at": 0}]})
        r = self.again(r)
        self.assertEqual([r.attempts[k].acked for k in ("1-1", "2-1")], [False, True])
        r.learn(7)
        r = self.again(r)
        self.assertEqual([a.acked for a in r.attempts.values()], [False, False])
        for a in r.attempts.values():
            a.told = a.version
        with self.later(8):
            r.forget()
            self.assertEqual(len(r.attempts), 2, "the only log there is was deleted")
            r.settle({"acked": [[1, 1]]})
            r.forget()
        self.assertEqual(len(r.attempts), 2, "its days count from the acknowledgement that holds")

    def test_many_logs_are_sent_again_a_few_at_a_time(self):
        r = self.runner()
        for job in range(1, 31):
            self.ended(r, job, log=b"log of %d" % job)
        r.thread.reset_mock()
        for _ in range(2):
            r.settle({"gaps": [{"job": job, "attempt": 1, "at": 0} for job in range(1, 31)]})
        self.assertLessEqual(r.thread.call_count, 2)
        sent, away = {}, [True, True]

        def call(url, token, method, path, data, timeout):
            if away:
                away.pop()
                raise wire.Unreachable("away")
            sent[path.split("job=")[1].split("&")[0]] = data
            return {"at": len(data)}
        with mock.patch.object(wire, "call", call), mock.patch.object(loop.time, "sleep"):
            while not r.due.empty():
                r.replaying()
        self.assertEqual(sent, {str(job): b"log of %d" % job for job in range(1, 31)})
        self.assertEqual(r.replays, set())

    def test_nobody_gets_a_workspace_while_its_job_runs_on(self):
        r = self.runner()
        r.take(self.grant(r, 1))
        a, w = r.attempts["1-1"], r.spaces.make(self.grant(r, 1), "1-1", 1)
        begin(a.at, 1).close()
        a.workspace, looks = w, []

        def leave_nothing(at, plan):
            looks.append((a.state, a.placed, w.holder, a.end))
            return len(looks) == 3
        with mock.patch.object(launch, "leave_nothing", leave_nothing), mock.patch.object(loop.time, "sleep"):
            r.live(a)
        self.assertEqual(looks, [("running", True, "1-1", None)] * 3)
        self.assertEqual((a.state, w.holder), ("ended", None))

    def test_a_control_group_that_cannot_be_read_is_not_gone(self):
        at, clock = self.base / "1-1", iter(range(1000))
        (at / "group/cgroup.procs").mkdir(parents=True)
        (at / "group/cgroup.events").mkdir()
        record.replace(at / "box.json", {"group": str(at / "group")})
        with mock.patch.object(launch, "time", mock.Mock(monotonic=lambda: next(clock))):
            self.assertFalse(launch.leave_nothing(at, {"mark": "x"}))
            standin.shutil.rmtree(at / "group")
            self.assertTrue(launch.leave_nothing(at, {"mark": "x"}))

    def test_a_continuation_that_never_starts_leaves_the_workspace_to_the_next_try(self):
        r = self.runner()
        w = r.spaces.make(self.grant(r, 1), None, 1)
        w.tree.mkdir()
        w.save(job=1, attempt=1, commit="c", origin=None)
        r.take(self.grant(r, 2, workspace=w.id, submission={"in": 1, "commit": "c", "needs": {"cores": 1, "gb": 0.01}}))
        with mock.patch.object(launch, "start", lambda *_: "no systemd today"), mock.patch.object(r, "check"):
            r.live(r.attempts["2-1"])
        self.assertEqual((r.attempts["2-1"].state, w.state["job"], w.holder), ("refused", 1, None))

    def test_sources_do_not_pile_up(self):
        c = standin.Coordinator(self.base)
        self.addCleanup(c.server_close)
        self.addCleanup(c.shutdown)
        r, stopped, noise = self.runner(), threading.Event(), [os.urandom(100000).hex() for _ in range(3)]
        commits = [c.state({"a": text, "b": "same"}) for text in noise]

        def fetch(commit):
            return lambda have: c.git("pack-objects", "--stdout", "--revs", "--thin", "-q", data="".join(
                f"{line}\n" for line in (commit, *(f"^{h}" for h in have))).encode())
        for commit in commits:
            repo = r.repos.ensure("a/b", commit, fetch(commit), stopped)
        w = r.spaces.make(self.grant(r, 1), "x", 1)
        w.save(commit=commits[0])
        r.take(self.grant(r, 2, submission={"commit": commits[1]}))

        def there(commit):
            return standin.subprocess.run(["git", "--git-dir", str(repo), "rev-list", "--objects", commit], capture_output=True).returncode == 0

        def size():
            return sum(p.stat().st_size for p in repo.rglob("*") if p.is_file())
        before = size()
        with mock.patch.object(machine, "disk_free", lambda _: 0), mock.patch.object(machine, "disk_wanted", lambda _: 1):
            r.make_room()
            self.assertEqual([there(commit) for commit in commits], [True, True, False])
            self.assertLess(size(), before * 0.8)
            r.repos.ensure("a/b", commits[2], fetch(commits[2]), stopped)
            self.assertTrue(there(commits[2]))
            w.save(commit=None)
            r.attempts["2-1"].state = "refused"
            r.make_room()
        self.assertFalse(repo.exists())
        r.repos.ensure("a/b", commits[2], fetch(commits[2]), stopped)
        with self.later(8):
            r.repos.tidy(stopped, r.sources_in_use)
        self.assertFalse(repo.exists(), "a source that nothing asked for in days")

    def test_what_is_on_its_way_stays_when_room_is_made(self):
        """A machine short of room threw away what had come of a directory so far, and the job had the rest, as if it were all."""
        served = self.base / "elsewhere"
        for n in range(6):
            (served / "9-1/out/bin").mkdir(parents=True, exist_ok=True)
            (served / f"9-1/out/bin/{n}").write_bytes(os.urandom(2 << 20))
        server = outputs.Server(("127.0.0.1", 0), served, "key")
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        r = self.runner()
        r.take(self.grant(r, 1))
        a = r.attempts["1-1"]
        a.workspace = r.spaces.make(self.grant(r, 1), "1-1", time.time())
        a.workspace.tree.mkdir(parents=True, exist_ok=True)
        a.origin = {}
        given = {"job": 9, "attempt": 1, "path": "bin", "url": f"{server.url}/out/9-1/bin", "ticket": wire.ticket("key", "9-1/bin", int(time.time()) + 60)}
        read, reads = outputs.Reading.read, []

        def slowly(reading, size=-1):
            reads.append(size)
            if len(reads) == 6:
                clean()
            return read(reading, size)
        free = mock.patch.multiple(machine, disk_wanted=lambda _: 100.0, disk_free=lambda _: 0 if reads else 100)
        clean = lambda: r.drop_fetched(0, short=True)
        with free, mock.patch.object(outputs.Reading, "read", slowly):
            r.input(a, given)
        self.assertGreater(len(reads), 6)
        got = a.workspace.tree / "bin"
        self.assertEqual({p.name: p.read_bytes() for p in got.iterdir()}, {p.name: p.read_bytes() for p in (served / "9-1/out/bin").iterdir()})

        reads.clear()       # and whoever takes it away all the same is noticed
        clean = lambda: [outputs.delete(at / "new") for at in self.base.glob("tree/.scratch-*")]
        (self.base / "tree/of").mkdir(parents=True)
        with mock.patch.object(outputs.Reading, "read", slowly), self.assertRaises(OSError):
            outputs.fetch(given["url"], given["ticket"], self.base / "tree/of", "bin", threading.Event())
        self.assertFalse((self.base / "tree/of/bin").exists())

    @unittest.skipUnless(shutil.which("zstd"), "no zstd")
    def test_outputs_come_compressed_whole_or_not_at_all(self):
        tree = self.base / "attempts/1-1/out/bin"
        tree.mkdir(parents=True)
        (tree / "tool").write_bytes(b"many times the same " * 400_000)
        (tree / "tool").chmod(0o755)
        (tree / "noise").write_bytes(os.urandom(3 << 20))
        server = outputs.Server(("127.0.0.1", 0), self.base / "attempts", "key")
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"{server.url}/out/1-1/"
        root, never = self.base / "tree", threading.Event()
        root.mkdir()

        def fetch(path, to, stopped=never):
            return outputs.fetch(url + path, wire.ticket("key", f"1-1/{path}", int(time.time()) + 60), root, to, stopped)
        with mock.patch.object(shutil, "which", lambda _: None):
            plain = fetch("bin", "plain"), fetch("bin/tool", "tool0")
        for came, asked in zip(plain, (("bin", "bin"), ("bin/tool", "tool"))):
            self.assertLess(fetch(*asked), came / 2)
        for at in (root / "bin/tool", root / "tool", root / "tool0", root / "plain/tool"):
            self.assertEqual((at.read_bytes(), at.stat().st_mode & 0o777), ((tree / "tool").read_bytes(), 0o755))
        self.assertEqual((root / "bin/noise").read_bytes(), (tree / "noise").read_bytes())
        whole = outputs.Chunked.write
        for cut in (lambda *_: (_ for _ in ()).throw(OSError("the line broke")), lambda self, data: whole(self, data[:len(data) // 2])):
            with mock.patch.object(outputs.Chunked, "write", cut), \
                    self.assertRaises((OSError, http.client.HTTPException)):
                fetch("bin", "cut")
            self.assertFalse((root / "cut").exists())
        stopped = threading.Event()
        stopped.set()
        with self.assertRaises(loop.Stopped):
            fetch("bin", "cut", stopped)

        def by_length(handler, at):         # as the coordinator sends a directory
            _, _, length, pieces = outputs.packed(at)
            data = b"".join(pieces)
            handler.send_response(200)
            handler.send_header("Content-Type", "application/x-tar")
            handler.send_header("Content-Length", str(length))
            handler.end_headers()
            handler.wfile.write(data[:cut])
            handler.close_connection = True
        with mock.patch.object(outputs.Handler, "send", by_length):
            for cut in (512, 1 << 20):      # after the first header it reads as a whole archive
                with self.assertRaises((OSError, http.client.HTTPException)):
                    fetch("bin", "cut")
            cut = None
            fetch("bin", "whole")
        self.assertEqual((sorted(os.listdir(root / "whole")), (root / "cut").exists()), (["noise", "tool"], False))

    def test_a_number_of_a_process_is_not_the_process(self):
        r = self.runner()
        r.take(self.grant(r, 1, gpu=0))
        at = r.attempts["1-1"].at
        other = standin.subprocess.Popen([standin.sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        time.sleep(0.2)
        (at / "pids").write_text(f"{other.pid}\n")
        record.replace(at / "programs.json", {other.pid: ["another birth", time.time()]})
        self.assertIsNone(r.owner(other.pid), "somebody else's process counts as the job's")
        record.replace(at / "programs.json", {other.pid: [procs.look(other.pid).birth, time.time()]})
        self.assertEqual(r.owner(other.pid), "1-1")
        other.kill()
        other.wait()
        self.assertEqual(r.owner(other.pid), "1-1")
        with self.later(1):
            self.assertIsNone(r.owner(other.pid), "a number whose process is long gone")

    def test_a_card_that_fills_up_loses_the_latest_job_that_has_more_than_was_kept_for_it(self):
        r = self.runner()
        jobs = []
        for job, (kept, uses) in enumerate(((2.0, 9.0), (2.0, 8.0), (2.0, 1.0), (None, 5.0), (2.0, 10.4)), 1):
            r.take(self.grant(r, job, gpu=0, submission={"needs": {"cores": 1, "gb": 1, "gpu_gb": 10.0}}, reserve_gpu_gb=kept))
            a = r.attempts[f"{job}-1"]
            a.state, a.placed, a.gpu_gb = "running", True, uses
            (a.at / "began").write_text(json.dumps({"at": job}))
            jobs.append(a)
        card = {"index": 0, "gb": 24.0, "used_gb": 22.9}
        r.squeeze_card(card, jobs[:4])
        self.assertFalse(any((a.at / "stop").exists() for a in jobs))
        card["used_gb"] = 23.1
        r.squeeze_card(card, jobs[1:4])         # one alone goes on
        r.squeeze_card(card, jobs[:1])
        self.assertFalse(any((a.at / "stop").exists() for a in jobs))
        r.squeeze_card(card, jobs[:4])
        r.squeeze_card(card, jobs)              # its memory comes back in a moment
        self.assertEqual([(a.at / "stop").exists() for a in jobs], [False, True, False, False, False])
        self.assertEqual((jobs[1].at / "stop").read_text(), "room")
        (jobs[1].at / "stop").unlink()
        jobs[4].gpu_gb = 10.7                   # beyond what it asked for
        r.squeeze_card(card, jobs)
        self.assertEqual([(a.at / "stop").exists() for a in jobs], [False, False, False, False, True])
        self.assertEqual((jobs[4].at / "stop").read_text(), "memory")

    def test_what_is_kept_of_a_card_for_a_job_that_has_run_for_a_while(self):
        r = self.runner()
        for job, (kept, ago, peak, says) in enumerate(((6.0, 60, .5, 6.0), (6.0, 180, .5, 2.0), (6.0, 180, 4.0, 6.0), (None, 180, .5, 8.0), (8.0, 180, .5, 8.0)), 1):
            r.take(self.grant(r, job, gpu=0, submission={"needs": {"cores": 1, "gb": 1, "gpu_gb": 8.0}}, reserve_gpu_gb=kept))
            a = r.attempts[f"{job}-1"]
            a.state, a.gpu_peak = "running", peak
            (a.at / "began").write_text(json.dumps({"at": time.time() - ago}))
            a.settle_card()
            self.assertEqual((a.reserve_gpu_gb, a.entry(False)["use"]["kept_gpu_gb"]), (says, says), job)
            a.gpu_peak = 7.0            # the rest is promised to others by now
            a.settle_card()
            self.assertEqual((a.reserve_gpu_gb, loop.Attempt(a.at).reserve_gpu_gb), (says, says), job)

    def test_how_long_a_job_has_nothing_on_its_card(self):
        r = self.runner()
        r.take(self.grant(r, 1, gpu=0))
        a = r.attempts["1-1"]
        a.placed, now, programs = True, [100.0], {}
        card = {"index": 0, "name": "Card", "gb": 24.0, "use": .5, "used_gb": 1.0, "programs": programs}
        with mock.patch.object(loop.gpu, "cards", lambda: [dict(card)]), mock.patch.object(loop.gpu, "shares", lambda: {}), \
                mock.patch.object(r, "owner", lambda pid: "1-1"), mock.patch.object(loop.time, "monotonic", lambda: now[0]):
            r.look_at_cards()       # it is prepared: not its time yet
            a.state = "running"
            for passed, there in ((50, {}), (2, {}), (2, {}), (2, {7: 1.0}), (2, {7: 1.0}), (300, {})):
                now[0] += passed
                programs.clear()
                programs.update(there)
                r.look_at_cards()
        self.assertEqual(record.read(a.at / "gpu.json"), {"peak_gb": 1.0, "used_s": 2.0, "off_s": 34.0, "short": False})       # of a long gap no more than half a minute
        again = loop.Attempt(a.at)
        self.assertEqual((again.gpu_peak, again.gpu_s, again.gpu_off_s), (1.0, 2.0, 34.0))

    def test_a_card_fault_ends_the_job_it_names(self):
        r = self.runner()
        for job in (1, 2):
            r.take(self.grant(r, job, gpu=0))
            r.attempts[f"{job}-1"].state = "running"
            begin(r.attempts_at / f"{job}-1", 1).close()
        record.replace(r.attempts_at / "2-1/programs.json", {4000001: ["1", time.time()], 4000002: ["1", time.time()]})
        with mock.patch.object(loop.time, "sleep"):
            r.fault(13, 4000009, "nobody's")
            r.fault(45, 4000002, "a victim's")
            r.fault(31, 4000002, "its own")
        self.assertEqual([(r.attempts_at / f"{j}-1/stop").exists() for j in (1, 2)], [False, True])
        self.assertEqual((r.attempts_at / "2-1/stop").read_text(), "gpu-fault")


class Cards(unittest.TestCase):
    XML = b"""<?xml version="1.0" ?><nvidia_smi_log><attached_gpus>1</attached_gpus><gpu id="00000000:00:04.0">
      <product_name>NVIDIA L4</product_name><fb_memory_usage><total>23034 MiB</total><reserved>300 MiB</reserved><used>5210 MiB</used>
      <free>17500 MiB</free></fb_memory_usage><utilization><gpu_util>37 %</gpu_util><memory_util>2 %</memory_util></utilization>
      <processes><process_info><gpu_instance_id>N/A</gpu_instance_id><pid>4242</pid><type>C</type><process_name>x</process_name>
      <used_memory>2048 MiB</used_memory></process_info><process_info><pid>4242</pid><type>C+G</type><used_memory>2048 MiB</used_memory>
      </process_info><process_info><pid>7</pid><type>G</type><used_memory>N/A</used_memory></process_info></processes></gpu></nvidia_smi_log>"""

    def test_what_nvidia_smi_says(self):
        self.assertEqual(gpu.parse_cards(self.XML), [{"index": 0, "name": "NVIDIA L4", "gb": 22.5, "used_gb": 5.09, "use": 0.37,
                                                      "programs": {4242: 2.0, 7: 0.0}}])
        self.assertEqual(gpu.parse_shares("# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command \n"
                                          "# Idx           #    C/G      %      %      %      %      %      %    name \n"
                                          "    0       4242     C     35      3      -      -      -      -    python3        \n"
                                          "    0       4242   C+G     35      3      -      -      -      -    python3        \n"
                                          "    1       4242     C     20      3      -      -      -      -    python3        \n"
                                          "    0          -     -      -      -      -      -      -      -    -              \n"), {4242: 0.55})

    def test_faults(self):
        self.assertEqual(gpu.fault("[  9.1] NVRM: Xid (PCI:0000:00:04): 31, pid=4242, name=x, Ch 00000008, intr 00000000. MMU Fault")[:2], (31, 4242))
        self.assertEqual(gpu.fault("NVRM: Xid (PCI:0000:00:04): 13, pid='4242', name=x, Graphics Exception")[:2], (13, 4242))
        self.assertEqual(gpu.fault("NVRM: Xid (PCI:0000:01:00): 79, pid='<unknown>', name=<unknown>, GPU has fallen off the bus.")[:2], (79, None))
        self.assertEqual(gpu.fault("NVRM: Xid (PCI:0000:00:03): 109, pid=1819157, name=exe, channel 0x00000021, errorString CTX SWITCH TIMEOUT, "
                                   "Info 0x1bc01f")[:2], (109, 1819157))
        self.assertIsNone(gpu.fault("NVRM: loading"))


class Mac(unittest.TestCase):
    """A Mac's own graphics part, and launchd."""

    def registry(self, *clients):
        return [{"model": "Apple M9", "PerformanceStatistics": {"Device Utilization %": 40}, "IORegistryEntryChildren": [
            {"IOUserClientCreator": f"pid {pid}, prog", "AppUsage": [] if ns is None else [{"API": "Metal", "accumulatedGPUTime": ns}]}
            for pid, ns in clients] + [{"IOObjectClass": "of another sort"}]}]

    def test_who_works_on_the_card(self):
        found = gpu.parse_registry(self.registry((7, 5), (7, 6), (8, None), (9, 0)), {7: 2.0}, 64.0)
        self.assertEqual(found, [{"index": 0, "name": "Apple M9", "gb": 64.0, "used_gb": 2.0, "use": 0.4, "programs": {7: 2.0, 9: 0.0}}])

    def test_the_time_a_program_had(self):
        with mock.patch.object(gpu, "_last", (0.0, {})), mock.patch.object(gpu, "_had", {}):
            self.assertEqual(gpu._since(self.registry((7, 10 ** 9)), lambda: 10.0), {})
            shares = gpu._since(self.registry((7, 10 ** 9), (7, 5 * 10 ** 8), (8, 9 ** 9)), lambda: 12.0)
            self.assertEqual(shares, {7: 0.25})

    @unittest.skipIf(procs.LINUX, "launchd is macOS's")
    def test_the_service(self):
        with tempfile.TemporaryDirectory() as at, mock.patch.object(install, "AGENT", f"com.doperpowers.test-{os.getpid()}"):
            config = pathlib.Path(at).resolve() / "config.json"
            config.write_text(json.dumps({"name": "mac", "coordinator": "http://127.0.0.1:9", "token": "t"}))
            lock = config.parent / "store/lock"
            try:
                for _ in range(2):          # an update takes the place of the one that runs
                    status, said = install.install(config)
                    self.assertEqual((status, record.locked(lock)), (0, True), said)
                first = int(lock.read_text())
                os.kill(first, 9)
                until = time.monotonic() + 20
                while not (record.locked(lock) and int(lock.read_text() or 0) not in (0, first)):
                    self.assertLess(time.monotonic(), until, "launchd did not start it again")
                    time.sleep(.1)
            finally:
                status, said = install.uninstall(config)
            self.assertEqual((status, record.locked(lock), (install.AGENTS / f"{install.AGENT}.plist").exists()), (0, False, False), said)


class Processes(unittest.TestCase):
    def test_a_mark_is_looked_for_in_the_environment_alone(self):
        mark, script, since = "DEVCLOUD_ATTEMPT=test/1-1/", "import time; time.sleep(60)", time.time()
        quoting = standin.subprocess.Popen([standin.sys.executable, "-c", script, mark])
        marked = standin.subprocess.Popen([standin.sys.executable, "-c", script], start_new_session=True,
                                          env={**os.environ, "DEVCLOUD_ATTEMPT": "test/1-1/"})
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in (quoting, marked)])
        family = procs.Family(mark, since)      # from before they start, as a job's: a start is known to the second or so
        end = time.monotonic() + 10
        while marked.pid not in (found := family.scan(again=True)) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(list(found), [marked.pid])


    def test_a_group_s_number_used_again(self):
        def process(pid, parent=1, group=5, birth="old"):
            return procs.Process(pid, parent, group, birth, 0.0, 0, os.getuid(), "x")
        there = {}
        with mock.patch.object(procs, "snapshot", lambda: dict(there)), mock.patch.object(procs, "environ", lambda _: b""), \
                mock.patch.object(procs, "_session", lambda pid: 5):
            family = procs.Family("mark", 0, firsts=[(5, "old")])
            there.update({5: process(5), 6: process(6)})
            self.assertEqual(sorted(family.scan()), [5, 6])
            del there[5]            # the command is over, what it left in its group is not
            there[7] = process(7, birth="new")
            self.assertEqual(sorted(family.scan()), [6, 7])
            there.clear()
            there.update({5: process(5, birth="new"), 8: process(8, 5)})
            self.assertEqual(family.scan(), {})
            self.assertEqual(procs.Family("mark", 0, firsts=[(5, "old")]).scan(), {})


class Commands(unittest.TestCase):
    def test_input_a_command_reads_late(self):
        data = os.urandom(1 << 20)
        out = workspace.run(["sh", "-c", "sleep 0.6; cat"], threading.Event(), data)
        self.assertEqual(out, data)

    def test_it_is_given_up(self):
        stopped = threading.Event()
        threading.Timer(0.1, stopped.set).start()
        with self.assertRaises(workspace.Stopped):
            workspace.run(["sleep", "60"], stopped)


class Toml(unittest.TestCase):
    def test_the_part_that_python_3_10_reads(self):
        text = ('# c\nwrap = "tools/env --x" # more\nprepare = \'npm "ci"\'\nprepare_on = [ "a\\tb", # x\n  \'b/*.json\',\n]\noutputs = []\n'
                '[env] # y\nA = "$HOME/a"\n B="[b]"\n')
        want = {"wrap": "tools/env --x", "prepare": 'npm "ci"', "prepare_on": ["a\tb", "b/*.json"], "outputs": [],
                "env": {"A": "$HOME/a", "B": "[b]"}}
        with mock.patch.dict("sys.modules", tomllib=None):
            self.assertEqual(workspace.parse_toml(text), want)
            for bad in ("x = 3", '[t\na = "b"', '[[t]]\na = "b"', 't = "x"\n[t]\na = "b"', 'a "b"', 'a = "x', 'a = ["b" "c"]'):
                with self.assertRaises(ValueError):
                    workspace.parse_toml(bad)


if __name__ == "__main__":
    unittest.main()
