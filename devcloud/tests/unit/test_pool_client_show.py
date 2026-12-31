"""What the pool's client shows (pool/client/show.py), and `get` (outputs.py), against the stand-in coordinator."""

import io
import json
import os
import tarfile
import time

from pool_standin import ClientBase

NEEDS = {"cores": 8, "gb": 16, "gpu": False, "gpu_gb": None, "alone": False, "risky": False}


class ShowTest(ClientBase):
    def three(self):
        """One job that runs, one that waits, one that is over."""
        for command in ("make -j8", "ctest\n --preset release", "render"):
            self.client("run", "--detach", "--cores", "8", "--gb", "16", "--", command)
        now = time.time()
        self.pool.change(412, state="running", machine="blue", granted=now - 131, began=now - 130, submitted=now - 140,
                         use={"cores": 5.2, "gb": 9.0}, doing="")
        self.pool.change(413, submitted=now - 180, estimate={"start": now + 600, "end": now + 900},
                         reason={"kind": "cores", "machine": "blue", "holders": [412], "until": now + 600,
                                 "text": "8 cores on blue are held by job 412"})
        self.pool.change(414, state="running", machine="green", granted=now, began=now)
        self.pool.finish(414, exit=1)
        self.pool.machines.update({
            "blue": {"name": "blue", "state": "open", "heard": now, "reachable": True, "projects": "all", "ssh": "dev@blue",
                     "facts": {"cores": 16, "gb": 62.7, "gpus": [{"index": 0, "name": "A", "gb": 24}]},
                     "now": {"open": True, "busy_cores": 9.1, "free_gb": 31.7, "disk_free_gb": 54.2,
                             "gpus": [{"index": 0, "use": 0.2, "used_gb": 5.1}]}, "running": [412], "granted": []},
            "green": {"name": "green", "state": "open", "heard": now - 300, "reachable": False, "projects": ["a/b"],
                      "facts": {"cores": 8, "gb": 30, "gpus": []}, "now": {"open": True, "busy_cores": 0, "free_gb": 29,
                                                                          "disk_free_gb": 200, "gpus": []}},
            "new": {"name": "new", "state": "open", "heard": None, "projects": []}})
        return now

    def test_top(self):
        now = self.three()
        self.pool.windows.append({"project": "a/b", "until": now + 60, "why": "a demo", "by": "x#1"})
        code, out, err = self.client("top")
        at = r"(?:\w{3} )?" + time.strftime("%H:%M", time.localtime(now + 600))   # the weekday too once it is tomorrow
        lines = out.splitlines()
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(lines[0], r"^blue +open +9\.1/16 cores +31/63 GB +GPU 20% 5\.1/24 GB +54\.2 GB free$")
        self.assertRegex(lines[1], r"^  412  runs  2m1\ds  5\.2/8 cores, 9/16 GB  make -j8  0123abcd$")
        self.assertRegex(lines[2], r"^green +not heard for 5m\S* +0/8 cores +1/30 GB +- ")
        self.assertRegex(lines[3], r"^new +never reported$")
        self.assertEqual(lines[4], "waiting: 1")
        self.assertRegex(lines[5], r"^  413  ctest --preset release  \(0123abcd, for 3m\S*\)$")
        self.assertRegex(lines[6], rf"^      8 cores on blue are held by job 412, until about {at} \(in \S+\); starts about {at}$")
        self.assertRegex(lines[7], r"^first until \S+: a/b, a demo \(x#1\)$")
        self.assertEqual(len(lines), 8)
        self.assertEqual(set(json.loads(self.client("top", "--json")[1])) >= {"machines", "jobs", "generation"}, True)

    def test_top_of_an_empty_pool(self):
        self.assertIn("devcloud add <ssh target>", self.client("top")[1])
        self.assertIn("devcloud add <ssh target>", self.client("machines")[2])

    def test_ps(self):
        self.three()
        code, out, _ = self.client("ps")
        lines = out.splitlines()
        self.assertEqual([line.split()[:3] for line in lines[1:4]], [["414", "exit", "1"], ["413", "waits", "-"],
                                                                     ["412", "runs", "blue"]])
        self.assertTrue(lines[4].startswith("job 413 waits: 8 cores on blue are held by job 412"))
        self.assertEqual(len(json.loads(self.client("ps", "--json", "--state", "queued")[1])), 1)
        one = self.client("ps", "412")[1]
        for words in ("job 412 runs on blue, for 2m1", "make -j8", "someone/thing work ", "8 cores, 16 GB", "5.2 cores, 9 GB"):
            self.assertIn(words, one)
        self.assertIn("job 414 on green: exit 1", self.client("ps", "414")[1])
        code, out, err = self.client("ps", "--project", "no/body")
        self.assertEqual((code, out), (0, ""))
        self.assertIn("--all", err)

    def test_a_job_that_stands_still_says_so(self):
        self.three()
        self.pool.change(412, doing="stands still since 12:31 UTC: a landing's gate has the processors")
        said = "stands still since 12:31 UTC: a landing's gate has the processors"
        out = self.client("ps")[1]
        self.assertIn("412  stands still  blue", out)
        self.assertIn(f"job 412 on blue {said}. It goes on from there by itself", out)
        self.assertIn(said, self.client("top")[1])
        self.assertEqual(self.client("ps", "412")[1].count(said), 1)

    def test_jobs_whose_fate_is_not_known(self):
        self.three()
        self.pool.change(412, state="unknown", unknown=True)
        self.pool.change(413, state="lost", ended=time.time(), why="A lost machine may have run it since the last copy.")
        code, out, _ = self.client("ps", "--state", "unknown")
        self.assertEqual((code, [line.split()[:3] for line in out.splitlines()[1:]]), (0, [["412", "unknown", "blue"]]))
        rows = [line.split() for line in self.client("ps")[1].splitlines()]
        self.assertEqual([row[1] for row in rows if row[0] == "413"], ["lost"])

    def test_logs(self):
        self.pool.run_all(log=b"".join(b"%d\n" % n for n in range(5000)), exit=4)
        self.client("run", "--", "x")
        self.pool.cap = 1000
        whole = self.client("logs", "412")
        self.assertEqual((whole[0], whole[1].splitlines()[-1], len(whole[1].splitlines())), (0, "4999", 5000))
        self.assertEqual(self.client("logs", "--tail", "2", "412")[1], "4998\n4999\n")
        self.assertEqual(self.client("logs", "--from", str(len(whole[1]) - 5), "412")[1], "4999\n")
        self.assertEqual(self.client("logs", "-f", "--tail", "1", "412")[:2], (4, "4999\n"))

    def test_logs_of_a_job_that_goes_on(self):
        self.pool.play = lambda job: self.pool.change(412, log=b"abc", state="running", machine="blue")
        self.client("run", "--detach", "--", "x")
        time.sleep(0.1)
        code, out, err = self.client("logs", "412")
        self.assertEqual((code, out), (0, "abc"))
        self.assertIn("devcloud logs -f --from 3 412", err)

    def test_cancel(self):
        self.client("run", "--detach", "--", "x")
        self.client("run", "--detach", "--", "y")
        self.pool.change(413, state="running", machine="blue")
        code, out, _ = self.client("cancel", "412", "413")
        self.assertEqual((code, out), (0, "job 412: cancelled\njob 413: blue is told to end it; see it end with: "
                                          "devcloud ps 413\n"))

    def test_machines(self):
        self.three()
        out = self.client("machines")[1].splitlines()
        self.assertEqual([line.split()[0] for line in out], ["machine", "blue", "green", "new"])
        self.client("machines", "blue", "--state", "draining", "--projects", "a/b,c/d", "--may", "start,stop")
        blue = self.pool.machines["blue"]
        self.assertEqual((blue["state"], blue["projects"], blue["permissions"]),
                         ("draining", ["a/b", "c/d"], {"start": True, "stop": True, "delete": False}))
        self.assertIn("draining", self.client("machines", "blue")[1])
        self.client("machines", "green", "--state", "out")          # nobody misses its reports
        self.assertRegex(self.client("machines", "green")[1], r"green +out of the pool for now +8 cores +30 GB")
        code, _, err = self.client("machines", "red")
        self.assertEqual(code, 240)
        self.assertIn("there are: blue, green, new", err)
        self.assertEqual(self.client("machines", "blue", "--may", "fly")[0], 240)

    def test_the_machines_that_agents_live_on_stand_below_the_pool_s(self):
        self.three()
        now, price = time.time(), dict(on=.4659, off=.0069, currency="USD")
        host = dict(name="dc-a", account="g", made=now - 7200, since=now - 7200, type="e2", owner="abc123", expires=None, price=price, **{"is": "on"})
        self.pool.hosts = [host, host | dict(name="dc-b", owner=None, price={}, expires=now + 60, **{"is": "off"})]
        out = self.client("machines")[1].split("\n\n")
        self.assertEqual(len(out), 2)
        head, a, b = out[1].splitlines()
        self.assertRegex(a, r"^dc-a +on +e2 +\$0\.47 +2h00m ago +- +abc123$")
        self.assertRegex(b, r"^dc-b +off since (?:\w+ )?\S+ +e2 +not known +2h00m ago +\S.* +-$")
        self.assertNotIn("dc-a", self.client("machines", "blue")[1] + self.client("machines", "--json")[1])

    def test_first(self):
        code, out, _ = self.client("first", "2h", "--why", "a demo")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^someone/thing's jobs go first until \S")
        self.assertEqual(self.pool.windows[0]["seconds"], 7200)
        code, _, err = self.client("first", "2h", "--why", "mine")
        self.assertEqual(code, 240)
        self.assertIn("goes first already until 15:00", err)

    # --- get ---

    def tar(self, *members):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as tar:
            for info, data in members:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return out.getvalue()

    def made(self, **outputs):
        self.pool.run_all()
        self.client("run", "--", "x")
        self.pool.change(412, outputs=["build/tool", "build/my report"])
        entry, link = tarfile.TarInfo("deep/a"), tarfile.TarInfo("link")
        entry.mode = 0o755
        link.type, link.linkname = tarfile.SYMTYPE, "deep/a"
        self.pool.outputs.update({(412, "build/tool"): (b"\x7fELF" * 1000, "755"),
                                  (412, "build/my report"): (self.tar((entry, b"A"), (link, b"")), None)})

    def test_a_file_and_a_directory(self):
        self.made()
        self.pool.keeping = 1
        code, out, err = self.client("get", "412:build/tool")
        self.assertEqual(code, 0, err)
        self.assertRegex(out, r"^tool  \(4 kB in \S+\)$")
        self.assertIn("is asked to keep build/tool", err)
        tool = self.work / "tool"
        self.assertEqual((tool.read_bytes(), tool.stat().st_mode & 0o777), (b"\x7fELF" * 1000, 0o755))
        self.assertEqual(self.client("get", "412:build/my report/", "--to", "there")[0], 0)
        self.assertEqual((self.work / "there/deep/a").read_bytes(), b"A")
        self.assertEqual(os.readlink(self.work / "there/link"), "deep/a")
        self.assertTrue(os.access(self.work / "there/deep/a", os.X_OK))
        self.assertEqual(self.client("get", "412:build/tool", "--to", "new/")[0], 0)
        self.assertTrue((self.work / "new/tool").is_file())

    def test_all_of_a_jobs_outputs_and_what_is_there_already(self):
        self.made()
        self.assertEqual(self.client("get", "412")[0], 0)
        self.assertTrue((self.work / "job-412/build/my report/deep/a").exists())
        code, _, err = self.client("get", "412")
        self.assertEqual(code, 240)
        self.assertIn("--force", err)
        self.assertEqual(self.client("get", "412", "--force")[0], 0)
        self.assertEqual([p.name for p in (self.work / "job-412/build").iterdir() if p.name.startswith(".")], [])

    def test_half_an_output_is_none(self):
        self.made()
        for path, n in (("build/tool", 1), ("build/my report", 1)):
            self.pool.cut_after["GET", "/out/"] = n
            code, out, err = self.client("get", f"412:{path}")
            self.assertEqual((code, out), (241, ""), err)
            self.assertIn("run the same command again", err)
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), [".git", ".gitignore", "main.c"])

    def test_an_output_that_reaches_outside_stays_out(self):
        self.made()
        self.pool.outputs[412, "bad"] = (self.tar((tarfile.TarInfo("../../escaped"), b"x")), None)
        self.assertEqual(self.client("get", "412:bad")[0], 241)
        self.assertFalse((self.tmp / "escaped").exists())

    def test_what_is_gone_says_what_to_do(self):
        self.made()
        code, _, err = self.client("get", "412:build/other")
        self.assertEqual(code, 240)
        self.assertIn("no longer on blue", err)
        self.pool.change(412, outputs=[])
        self.assertIn("--out <path>", self.client("get", "412")[2])
