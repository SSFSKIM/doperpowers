"""The pool's runner against a stand-in coordinator: real runners, supervisors, git and commands on this machine."""

import contextlib
import http.client
import io
import json
import os
import pathlib
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

import pool_runner_standin as standin
from pool import wire
from pool.runner import gpu, launch, loop, machine, procs, record, workspace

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
        c.until(lambda: not c.now["open"] and c.now["why"] == "a timed run is on", "the rule in a report")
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
        c.grant(1, f"echo $CUDA_VISIBLE_DEVICES; echo $$ >> {tools}/pids; sleep 60", commit, gpu=0, needs={"gpu": True, "gpu_gb": 6})
        use = c.until(lambda: (a := c.attempts.get((1, 1))) and a["use"] and a["use"]["gpu_gb"] and a["use"], "the card's use")
        self.assertEqual((use["gpu"], use["gpu_gb"], c.now["gpus"]), (0.4, 5.0, [{"index": 0, "use": 0.4, "used_gb": 6.0, "pool_gb": 5.0}]))
        refused = self.run_job(2, "true", commit, gpu=0, needs={"gpu": True, "gpu_gb": 18})
        self.assertIn("17.0 GB are left on card 0", refused["why"])
        c.grant(3, "sleep 1; echo fine", commit, gpu=0, needs={"gpu": True, "gpu_gb": 6})
        c.reached(3, "running")
        with open(tools / "kernel", "a") as f:
            f.write(f"NVRM: Xid (PCI:0000:00:04): 31, pid={(tools / 'pids').read_text().strip()}, name=sh, Ch 00000008, MMU Fault\n")
        end = c.over(1)["end"]
        self.assertEqual((end["why"], end["gpu_gb"], c.log(1)), ("gpu-fault", 5.0, "0\n"))
        self.assertEqual((c.over(3)["end"]["why"], c.log(3)), ("exit", "fine\n"))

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
            holder = standin.subprocess.Popen([standin.sys.executable, "-m", "pool.runner.hold", str(lock), str(m.home)], cwd=launch.APP)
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

    def end_holder(self, m):
        with contextlib.suppress(OSError, ValueError):
            os.kill(int((m.home / "holder").read_text()), 9)


def standin_fcntl(f):
    import fcntl
    fcntl.flock(f, fcntl.LOCK_EX)


@unittest.skipUnless(launch.has_systemd(), "no systemd for this user here")
class JobsInUnits(Jobs):
    systemd = True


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
        self.assertIn("not to share", why(attempt(11, False, gpu=0, gpu_gb=1.0, risky=True)))
        self.assertIn("does not answer", why(attempt(12, False, gpu=1, gpu_gb=1.0)))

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
            with mock.patch.object(machine, "disk_free", side_effect=[50, 50, 50, 50, 100]):
                r.make_room()
            self.assertEqual([(a.at / "out/x").exists() for a in r.attempts.values()], [False, True, True])
            self.assertIn("retention", r.attempts["1-1"].not_kept["x"])
            self.assertEqual(sorted(r.spaces.all), ["ws1", "ws3", "ws4"])
            with mock.patch.object(machine, "disk_free", lambda _: 0):
                r.make_room()
        self.assertEqual((sorted(r.spaces.all), sorted(p.name for p in (self.base / "ws").glob("ws*"))), (["ws3", "ws4"],) * 2)
        self.assertEqual(r.spaces.make(self.grant(r, 9), None, now).id, "ws5")

    def test_a_card_fault_ends_the_job_it_names(self):
        r = self.runner()
        for job in (1, 2):
            r.take(self.grant(r, job, gpu=0))
            r.attempts[f"{job}-1"].state = "running"
            begin(r.attempts_at / f"{job}-1", 1).close()
        (r.attempts_at / "2-1/pids").write_text("4000001\n4000002\n")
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
      <used_memory>2048 MiB</used_memory></process_info><process_info><pid>4242</pid><type>G</type><used_memory>1024 MiB</used_memory>
      </process_info><process_info><pid>7</pid><type>G</type><used_memory>N/A</used_memory></process_info></processes></gpu></nvidia_smi_log>"""

    def test_what_nvidia_smi_says(self):
        self.assertEqual(gpu.parse_cards(self.XML), [{"index": 0, "name": "NVIDIA L4", "gb": 22.5, "used_gb": 5.09, "use": 0.37,
                                                      "programs": {4242: 3.0, 7: 0.0}}])
        self.assertEqual(gpu.parse_shares("# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command \n"
                                          "# Idx           #    C/G      %      %      %      %      %      %    name \n"
                                          "    0       4242     C     35      3      -      -      -      -    python3        \n"
                                          "    0          -     -      -      -      -      -      -      -    -              \n"), {4242: 0.35})

    def test_faults(self):
        self.assertEqual(gpu.fault("[  9.1] NVRM: Xid (PCI:0000:00:04): 31, pid=4242, name=x, Ch 00000008, intr 00000000. MMU Fault")[:2], (31, 4242))
        self.assertEqual(gpu.fault("NVRM: Xid (PCI:0000:00:04): 13, pid='4242', name=x, Graphics Exception")[:2], (13, 4242))
        self.assertEqual(gpu.fault("NVRM: Xid (PCI:0000:01:00): 79, pid='<unknown>', name=<unknown>, GPU has fallen off the bus.")[:2], (79, None))
        self.assertIsNone(gpu.fault("NVRM: loading"))


class Processes(unittest.TestCase):
    def test_a_mark_is_looked_for_in_the_environment_alone(self):
        mark, script = "DEVCLOUD_ATTEMPT=test/1-1/", "import time; time.sleep(60)"
        quoting = standin.subprocess.Popen([standin.sys.executable, "-c", script, mark])
        marked = standin.subprocess.Popen([standin.sys.executable, "-c", script], start_new_session=True,
                                          env={**os.environ, "DEVCLOUD_ATTEMPT": "test/1-1/"})
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in (quoting, marked)])
        family = procs.Family(mark, "/nowhere", time.time())
        end = time.monotonic() + 10
        while marked.pid not in (found := family.scan(again=True)) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(list(found), [marked.pid])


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
        text = '# c\nwrap = "tools/env --x" # more\nprepare = \'npm "ci"\'\nprepare_on = [ "a\\tb", # x\n  \'b/*.json\',\n]\noutputs = []\n'
        want = {"wrap": "tools/env --x", "prepare": 'npm "ci"', "prepare_on": ["a\tb", "b/*.json"], "outputs": []}
        with mock.patch.dict("sys.modules", tomllib=None):
            self.assertEqual(workspace.parse_toml(text), want)
            for bad in ("x = 3", '[t]\na = "b"', 'a "b"', 'a = "x', 'a = ["b" "c"]'):
                with self.assertRaises(ValueError):
                    workspace.parse_toml(bad)


if __name__ == "__main__":
    unittest.main()
