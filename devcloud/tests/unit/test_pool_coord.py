"""A grant may have arrived even if neither side heard the answer."""

import itertools
import pathlib
import subprocess
import tempfile
import unittest

import _path  # noqa: F401
from pool import wire
from pool.coord.plan import plan
from pool.coord.plan_api import Decision
from pool.coord.store import Store


def choose(now, jobs, machines, history):
    """A deliberately careless planner: even duplicate decisions must do no harm."""
    return [Decision(j.id, j.machine or j.submission.get("on") or "one", workspace=j.workspace)
            for j in jobs for _ in range(2)]


def attempt(grant, state="running", **fields):
    return dict(job=grant["job"], attempt=grant["attempt"], grant=grant,
                state=state, doing="", began=100, use={"cores": 2}, why="", outputs=[],
                not_kept={}, workspace=None, end=None, log_bytes=0) | fields


def ended(grant, log_bytes=0, why="exit", **fields):
    end = dict(exit=0 if why == "exit" else None, signal=None, why=why, began=100, ended=120,
               peak_gb=5, cpu_s=50, gpu_gb=0, log_bytes=log_bytes)
    return attempt(grant, "ended", end=end, log_bytes=log_bytes, **fields)


class Pool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)

        def git(*args, data=b""):
            return subprocess.run(["git", *args], cwd=folder.name, input=data,
                                  capture_output=True, check=True).stdout

        git("init", "-q")
        tree = git("mktree").strip().decode()
        cls.sha = git("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                      "commit-tree", tree, "-m", "empty").strip().decode()
        cls.pack = git("pack-objects", "--stdout", "--revs", data=(cls.sha + "\n").encode())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.now = 1000.0
        self.seq = itertools.count(1)
        self.keys = itertools.count(1)
        self.open("state")
        self.runner = self.store.machine(dict(name="one", projects="all"))["token"]
        self.report()

    def open(self, name, backup=None):
        state = self.root / name
        if backup:
            state.mkdir()
            (state / "record.sqlite").write_bytes(backup)
        self.store = Store(state, planner=choose, clock=lambda: self.now)
        self.addCleanup(self.store.close)
        self.generation = self.store.top()["generation"]

    def report(self, *attempts, machine="one", **fields):
        report = dict(incarnation="boot/store", seq=next(self.seq), full=True, generation=self.generation,
                      facts=dict(os="linux", arch="arm64", cores=8, gb=12, reserve_gb=2, disk_gb=100,
                                 serve="http://worker.invalid", gpus=[]),
                      now=dict(open=True, why="", busy_cores=0, pool_cores=0, free_gb=12,
                               disk_free_gb=80, gpus=[], people=0), workspaces=[], attempts=list(attempts))
        return self.store.report(machine, report | fields)

    def submission(self, **fields):
        return dict(key="%032x" % next(self.keys), project="test", worktree="work", commit=self.sha,
                    base=self.sha, dirty=False, command="make", cwd=".", name="", by="a",
                    needs=dict(cores=1, gb=6, gpu=False, gpu_gb=None, alone=False, risky=False, os="linux"),
                    limit_s=None, background=False, once=False, on=None, after=[], out=[], env={},
                    **{"in": None}) | fields

    def submit(self, **fields):
        return self.store.submit(self.submission(**fields), self.pack)["id"]

    def wait(self, machine="one", inc="boot/store"):
        return self.store.wait(machine, inc)

    def grant(self, **fields):
        job = self.submit(**fields)
        return next(g for g in self.wait()["grants"] if g["job"] == job)

    def states(self, *jobs):
        return [self.store.job(job)["state"] for job in jobs]


class TestRecord(Pool):
    def test_source_must_arrive_before_the_job_and_key_is_for_one_submission(self):
        body = self.submission()
        with self.assertRaises(wire.WireError) as error:
            self.store.submit(body, b"")
        self.assertEqual((error.exception.code, error.exception.body["have"]), ("need-source", []))
        self.assertEqual(self.store.jobs(), [])
        accepted = self.store.submit(body, self.pack)
        self.assertEqual(self.store.submit(body, b""), accepted)
        with self.assertRaises(wire.WireError) as error:
            self.store.submit(body | {"command": "other"}, b"")
        self.assertEqual(error.exception.code, "key-reused")
        self.assertEqual(len(self.store.jobs()), 1)
        self.assertTrue(self.store.source("one", "test", self.sha, []).read().startswith(b"PACK"))
        with self.assertRaises(wire.WireError):
            self.store.source("two", "test", self.sha, [])

    def test_store_not_planner_enforces_memory_state_and_projects(self):
        a, b = self.submit(), self.submit()
        self.assertEqual(self.states(a, b), ["granted", "queued"])
        self.store.machine({"state": "draining"}, "one")
        self.report(ended(self.wait()["grants"][0]))
        self.assertEqual(self.states(a, b), ["finished", "queued"])
        self.store.machine({"state": "open", "projects": []}, "one")
        self.assertEqual(self.states(b), ["queued"])
        self.store.machine({"projects": ["test"]}, "one")
        self.assertEqual(self.states(b), ["granted"])
        self.assertEqual(len(self.wait()["grants"]), 1)

    def test_of_a_card_the_record_keeps_what_the_grants_say_and_room_for_one_to_grow(self):
        card = dict(facts=dict(os="linux", cores=8, gb=60, reserve_gb=2, gpus=[dict(index=0, gb=20)]),
                    now=dict(open=True, busy_cores=0, pool_cores=0, free_gb=60, disk_free_gb=80, people=0, gpus=[dict(index=0, use=0, used_gb=0, pool_gb=0)]))
        self.report(**card)
        kept = {}
        self.store.planner = lambda now, jobs, machines, history: [
            Decision(j.id, "one", gpu=0, reserve_gpu_gb=kept.get(j.id, 3)) for j in jobs if j.state == "queued"]
        needs = dict(cores=1, gb=1, gpu=True, gpu_gb=9, alone=False, risky=False, os="linux")
        jobs = [self.submit(needs=needs) for _ in range(5)]
        self.assertEqual(self.states(*jobs), ["granted"] * 4 + ["queued"])         # 12 kept, and 6 more for any one of them
        self.assertEqual(self.store.job(jobs[4])["reason"]["kind"], "gpu-memory")
        first = next(g for g in self.wait()["grants"] if g["job"] == jobs[0])
        self.assertEqual(first["reserve_gpu_gb"], 3)
        kept.update({jobs[4]: 5})
        running = attempt(first, use=dict(cores=1, gb=1, gpu=0, gpu_gb=0, kept_gpu_gb=1))
        self.report(running, **card)
        self.assertEqual(self.states(jobs[4]), ["queued"])          # 10 kept, 5 for it, and 8 that the first may take
        running["use"]["kept_gpu_gb"] = 0
        kept.update({jobs[4]: 4})
        self.report(running, **card)
        self.assertEqual(self.states(jobs[4]), ["queued"])
        card["facts"]["gpu_room"] = .5                              # 9 kept, 4 for it, and half of the 9
        self.report(running, **card)
        self.assertEqual((self.states(jobs[4]), first["again"]), (["granted"], True))
        over = ended(first)
        over["end"].update(began=self.now, ended=self.now + 100, gpu_s=25, gpu_gb=2, why="exit")
        self.report(over, **card)
        self.assertEqual(tuple(self.store._one("SELECT gpu,gpu_gb,asked_gpu_gb FROM use_history WHERE job=?", jobs[0])), (.25, 2, 9))

    def test_a_job_that_filled_a_disk_is_over_and_one_that_was_in_the_way_runs_again(self):
        for why, state in (("disk", "finished"), ("disk-room", "queued"), ("still", "granted")):
            g = self.grant()
            over = ended(g, why=why)
            over["end"].update(began=self.now - 20, ended=self.now)
            self.report(over)
            self.assertEqual(self.states(g["job"]), [state])

    def test_a_job_that_ended_for_want_of_memory_does_not_go_right_back_there(self):
        g = self.grant()
        over = ended(g, why="room")
        over["end"].update(began=self.now - 20, ended=self.now)
        self.report(over)
        self.assertEqual((self.states(g["job"]), self.store.job(g["job"])["reason"]["kind"]), (["queued"], "memory"))
        self.now += 130
        self.report()
        self.assertEqual(self.states(g["job"]), ["granted"])

    def test_jobs_put_first_go_in_that_order_with_what_they_wait_for(self):
        self.store.planner = plan
        self.store.machine({"state": "draining"}, "one")
        others, build = [self.submit() for _ in range(3)], self.submit()
        held, late = self.submit(after=[{"job": build, "path": None}]), self.submit()
        body = {"why": "a landing", "by": "x#1"}
        self.assertEqual(self.store.first({"jobs": [held, late], **body})["jobs"], [build, held, late])
        self.assertEqual(self.store.first({"jobs": [others[2], held], **body})["jobs"], [build, held, others[2]])      # they keep their turn
        self.assertEqual([r["job"] for r in self.store.top()["first_jobs"]], [build, held, late, others[2]])
        self.store.machine({"state": "open"}, "one")
        for job in (build, held, late, others[2], others[0], others[1]):
            self.assertEqual(self.states(job), ["granted"])
            self.assertEqual(self.store.job(job)["first"], job not in others[:2])
            self.report(ended(self.wait()["grants"][0]))
        self.assertEqual(self.store.top()["first_jobs"], [])
        with self.assertRaises(wire.WireError) as error:
            self.store.first({"jobs": [build], **body})
        self.assertEqual(error.exception.code, "first")

    def test_a_job_is_given_the_store_of_compiled_files(self):
        self.assertNotIn("cache", self.grant())
        self.report(ended(self.wait()["grants"][0]))
        self.store.cache = "http://10.0.0.1:8734"
        given = self.grant(project="test")["cache"]
        self.assertEqual(given["url"], "http://10.0.0.1:8734/test")
        self.assertTrue(wire.ticket_holds(self.store.cache_key(), "cache/test", given["token"], self.now + 86400))

    def test_what_the_machine_says_it_keeps_for_a_job_is_kept(self):
        grant, second = self.grant(), self.submit()
        self.assertEqual(self.states(second), ["queued"])
        run = dict(job=grant["job"], attempt=1, state="running", began=self.now, why="", job_fault=False, end=None, outputs=[], not_kept={}, log_bytes=0)
        self.report(run | dict(use=dict(cores=1, gb=1, kept_gb=6)))
        self.assertEqual(self.states(second), ["queued"])
        self.report(run | dict(use=dict(cores=1, gb=1, kept_gb=2)))
        self.assertEqual(self.states(second), ["granted"])

    def test_unheard_absent_and_old_reports_are_not_fences(self):
        g = self.grant()
        j = g["job"]
        self.now += wire.UNHEARD_S + 1
        self.assertEqual(self.states(j), ["unknown"])
        self.assertEqual(self.wait()["grants"], [g])
        self.report()
        self.assertEqual(self.states(j), ["granted"])
        self.report(attempt(g), seq=8)
        self.report(attempt(g, "refused"), seq=7)
        self.report(attempt(g, "preparing"), seq=9)
        self.assertEqual(self.states(j), ["running"])
        self.assertFalse(self.wait()["grants"])
        self.report(ended(g), seq=10)
        self.report(attempt(g), seq=11)
        self.assertEqual(self.states(j), ["finished"])

    def test_cancel_queued_granted_running_and_final(self):
        g = self.grant()
        a, b = g["job"], self.submit()
        self.assertEqual(self.store.cancel(b)["state"], "cancelled")
        self.assertEqual(self.store.cancel(a)["state"], "granted")
        self.assertEqual(self.wait()["stop"], [[a, 1]])
        self.assertFalse(self.wait()["grants"])
        self.report()
        self.assertEqual(self.states(a), ["granted"])
        self.report(attempt(g, "refused"))
        self.assertEqual(self.states(a), ["cancelled"])
        h = self.grant()
        self.report(attempt(h))
        self.now += 46
        self.assertEqual(self.store.cancel(h["job"])["state"], "unknown")
        self.report(attempt(h))
        self.assertEqual(self.states(h["job"]), ["running"])
        self.report(ended(h, why="cancelled"))
        self.assertEqual(self.states(h["job"]), ["cancelled"])
        i = self.grant()
        self.report(ended(i))
        self.assertEqual(self.store.cancel(i["job"])["state"], "finished")

    def test_only_a_full_new_incarnation_can_fence_and_the_retired_one_cannot_return(self):
        g = self.grant()
        self.report(incarnation="new/store", full=False)
        self.assertEqual(self.wait()["grants"], [g])
        self.report(incarnation="new/store")
        [h] = self.wait(inc="new/store")["grants"]
        self.assertEqual((h["job"], h["attempt"]), (g["job"], 2))
        self.report(attempt(g, "refused"))
        self.assertEqual(self.wait(inc="new/store")["grants"], [h])
        self.report(attempt(h), incarnation="new/store")
        self.report(incarnation="another/store")
        [again] = self.wait(inc="another/store")["grants"]          # the machine went down under it: once more
        self.assertEqual((again["job"], again["attempt"]), (g["job"], 3))
        self.assertTrue(self.store.job(g["job"])["rerun_of_unknown_end"])

    def test_a_job_to_run_once_is_lost_with_its_machine_and_a_late_end_is_attached(self):
        h = self.grant(once=True)
        self.report(attempt(h))
        self.report(incarnation="another/store")
        self.assertEqual(self.states(h["job"]), ["lost"])
        self.report(ended(h), incarnation="another/store")
        job = self.store.job(h["job"])
        self.assertEqual((job["state"], job["end"]["exit"]), ("lost", 0))

    def test_refusal_retries_once_per_attempt_not_per_report(self):
        g = self.grant()
        for i in range(1, 4):
            [g] = self.wait()["grants"]
            self.assertEqual(g["attempt"], i)
            refused = attempt(g, "refused", why="invalid path", job_fault=True)
            self.report(refused)
            self.report(refused)
        self.assertEqual(self.states(g["job"]), ["lost"])

    def test_log_replay_no_ack_before_whole_log(self):
        g = self.grant()
        j = g["job"]
        self.assertEqual(self.store.append("one", j, 1, 0, b"ab"), {"at": 2})
        with self.assertRaises(wire.WireError) as gap:
            self.store.append("one", j, 1, 3, b"d")
        self.assertEqual(gap.exception.body["at"], 2)
        e = ended(g, 4)
        answer = self.report(e)
        self.assertEqual(answer["acked"], [])
        self.assertEqual(answer["gaps"], [dict(job=j, attempt=1, at=2)])
        self.assertEqual(self.states(j), ["finished"])
        self.assertEqual(self.store.append("one", j, 1, 1, b"bcd"), {"at": 4})
        self.assertEqual(self.report(e)["acked"], [[j, 1]])
        self.assertEqual(self.store.log(j, 0)[1], b"abcd")

    def test_restoring_unseen_attempts_reconciles_before_granting(self):
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        old = self.generation
        copy = self.store.backup()
        one = self.submission()
        a = self.store.submit(one, self.pack)["id"]
        [g] = self.wait()["grants"]
        b = self.submit(on="two")
        [h] = self.wait("two")["grants"]
        self.open("copy", copy)
        self.assertGreater(self.generation, old)
        self.report(attempt(g), generation=old)
        alias = self.store.submit(one, self.pack)["id"]
        c = self.submit()
        self.assertNotIn(alias, (a, b))
        self.assertEqual(self.states(c), ["queued"])
        self.report(attempt(g))
        self.assertEqual(self.store.top()["recover"]["waiting_for"], ["two"])
        self.assertEqual(self.states(a, alias, c), ["running", "running", "queued"])
        self.assertEqual(self.store.submit(one, b"")["id"], a)
        self.report(ended(h), machine="two")
        self.assertIsNone(self.store.top()["recover"])
        self.assertEqual(self.states(a, b, c), ["running", "finished", "queued"])
        self.report(ended(g))
        self.assertEqual(self.states(a, b, c), ["finished", "finished", "granted"])

    def test_restore_does_not_trust_invented_grants_or_launch_without_source(self):
        self.store.machine({"state": "draining"}, "one")
        j = self.submit()
        copy = self.store.backup()
        self.store.machine({"state": "open"}, "one")
        [grant] = self.wait()["grants"]
        self.open("copy", copy)
        fake = dict(grant, job=456)
        with self.assertRaises(wire.WireError):
            self.report(attempt(fake))
        self.assertIsNotNone(self.store.top()["recover"])
        self.report()
        self.assertEqual(self.states(j), ["lost"])
        self.assertIn("source", self.store.job(j)["why"])

    def test_a_restored_pending_grant_is_stopped_not_reissued(self):
        g = self.grant()
        j = g["job"]
        self.open("copy", self.store.backup())
        self.report()
        self.assertFalse(self.wait()["grants"])
        self.assertEqual(self.wait()["stop"], [[j, 1]])
        self.report(attempt(g, "refused"))
        self.assertEqual(self.states(j), ["lost"])

    def test_history_and_first(self):
        g = self.grant()
        self.report(ended(g))
        self.store.first(dict(project="test", seconds=20, why="demo", by="x"))
        with self.assertRaises(wire.WireError):
            self.store.first(dict(project="test", seconds=10, why="demo", by="y"))
        j = self.store.job(self.submit(needs=dict(cores=None, gb=None, gpu=False, gpu_gb=None)))
        self.assertTrue(j["first"])
        self.assertIsNone(j["asked"]["gb"])
        self.assertGreater(j["needs"]["gb"], 5)
        self.assertGreater(j["needs"]["cores"], 2.5)
        self.now += 21
        self.assertFalse(self.store.job(j["id"])["first"])

    def test_recovery_wait_does_not_stop_a_command_that_was_started_after_the_copy(self):
        g = self.grant()
        self.open("copy", self.store.backup())
        self.assertFalse(self.wait()["stop"])
        self.report(attempt(g))
        self.assertEqual(self.states(g["job"]), ["running"])
        self.assertFalse(self.wait()["stop"])

    def test_cancel_during_recovery_stops_the_attempt_not_yet_in_the_record(self):
        self.store.machine({"state": "draining"}, "one")
        j = self.submit()
        copy = self.store.backup()
        self.store.machine({"state": "open"}, "one")
        [g] = self.wait()["grants"]
        self.open("copy", copy)
        self.assertNotEqual(self.store.cancel(j)["state"], "cancelled")
        self.report(attempt(g))
        self.assertEqual(self.states(j), ["running"])
        self.assertEqual(self.wait()["stop"], [[j, 1]])
        self.report(ended(g, why="cancelled"))
        self.assertEqual(self.states(j), ["cancelled"])

    def test_lost_machine_can_hide_a_start_after_the_backup(self):
        self.store.machine({"state": "draining"}, "one")
        self.store.machine({"name": "two", "projects": "all"})
        j = self.submit()
        self.store.recover()
        self.generation = self.store.top()["generation"]
        h = self.submit()
        self.store.machine({"state": "open"}, "one")
        self.store.lost("two")
        self.report()
        self.assertEqual(self.states(j, h), ["lost", "granted"])

    def test_runner_cannot_corrupt_the_planners_inputs_for_everyone_else(self):
        with self.assertRaises((ValueError, wire.WireError)):
            self.report(facts={"gb": "bogus"})
        self.assertEqual(self.states(self.submit()), ["granted"])

    def test_use_history_includes_peaks_even_when_the_final_report_has_no_use(self):
        g = self.grant()
        self.report(attempt(g, use={"cores": 4.2, "gb": 2.0}))
        self.report(ended(g, use=None))
        j = self.store.job(self.submit(needs={"cores": None, "gb": None}))
        self.assertGreater(j["needs"]["cores"], 4.2)

    def test_reserve_the_workspace_until_the_continuation_takes_it(self):
        g = self.grant()
        ws = dict(id="ws1", project="test", worktree="work", commit=self.sha,
                  job=g["job"], attempt=1, busy=False)
        self.report(ended(g), workspaces=[ws])
        self.store.machine({"state": "draining"}, "one")
        j = self.store.submit(self.submission(commit=None, **{"in": g["job"]}), b"")["id"]
        self.assertEqual(self.wait()["reserved"], ["ws1"])
        self.store.machine({"state": "open"}, "one")
        [h] = self.wait()["grants"]
        self.assertEqual((h["job"], h["workspace"]), (j, "ws1"))
        self.assertEqual(self.wait()["reserved"], ["ws1"])
        self.report(ended(h), workspaces=[dict(ws, job=j)])
        k = self.submit(**{"in": g["job"]})
        self.assertEqual(self.states(k), ["lost"])

    def test_the_machine_named_or_the_job_gone_on_from_says_the_system(self):
        mac = dict(os="macos", arch="arm64", cores=8, gb=12, reserve_gb=2, disk_gb=100, serve="http://worker.invalid", gpus=[])
        self.store.machine(dict(name="mac", projects="all"))
        self.report(machine="mac", facts=mac)
        j = self.submit(on="mac")               # the client says linux of what it was not told
        [g] = self.wait("mac")["grants"]
        early = self.submit(**{"in": j})        # sent along, before the first has ended
        self.assertEqual(self.store.job(early)["needs"]["os"], "macos")
        self.report(ended(g), machine="mac", facts=mac,
                    workspaces=[dict(id="ws1", project="test", worktree="work", commit=self.sha, job=j, attempt=1, busy=False)])
        self.assertEqual([h["job"] for h in self.wait("mac")["grants"]], [early])
        self.assertEqual(self.store.job(self.submit())["needs"]["os"], "linux")

    def test_late_output_is_held_until_copied_and_ticket_names_one_attempt(self):
        g = self.grant()
        ws = dict(id="ws1", project="test", worktree="work", commit=self.sha,
                  job=g["job"], attempt=1, busy=False)
        self.report(ended(g), workspaces=[ws])
        path = "build/a b"
        j = self.submit(after=[dict(job=g["job"], path=path)])
        self.assertEqual(self.states(j), ["queued"])
        self.assertEqual(self.wait()["keep"], [dict(job=g["job"], attempt=1, path=path)])
        self.assertEqual(self.wait()["reserved"], ["ws1"])
        self.report(ended(g, outputs=[path]), workspaces=[ws])
        self.assertEqual(self.states(j), ["granted"])
        [ticket] = self.wait()["grants"][0]["inputs"]
        self.assertIn("/out/1-1/build/a%20b", ticket["url"])
        self.assertTrue(wire.ticket_holds(wire.digest(self.runner), "1-1/" + path, ticket["ticket"], self.now))
        self.assertFalse(wire.ticket_holds(wire.digest(self.runner), "2-1/" + path, ticket["ticket"], self.now))
        for _ in range(3):          # its reader may be long on its way, or run again
            self.now += 250
            self.store.expired()
        self.assertEqual(self.wait()["keep"], [dict(job=g["job"], attempt=1, path=path)])

    def test_a_job_whose_input_is_gone_says_which_and_that_it_did_not_start(self):
        g = self.grant()
        self.report(ended(g, not_kept={"lib": "kept until 2001-01-01 00:10 UTC", "none": "there was no such path"}))
        self.now = 1e9
        for path, why in (("lib", "was kept until 2001-01-01 00:10 UTC; make it again"), ("none", "is not kept: there was no such path")):
            j = self.submit(after=[dict(job=g["job"], path=path)])
            self.assertEqual((self.states(j), self.store.job(j)["why"]), (["lost"], f"Not started: {path} of job {g['job']} {why}"))

    def test_no_source_acceptance_for_commit_whose_tree_is_absent(self):
        with tempfile.TemporaryDirectory() as folder:
            def git(*args, data=b""):
                return subprocess.run(["git", *args], cwd=folder, input=data, capture_output=True, check=True).stdout
            git("init", "-q")
            blob = git("hash-object", "-w", "--stdin", data=b"hello").strip()
            tree = git("mktree", data=b"100644 blob " + blob + b"\tfile\n").strip().decode()
            sha = git("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                      "commit-tree", tree, "-m", "incomplete").strip().decode()
            pack = git("pack-objects", "--stdout", data=(sha + "\n").encode())
            with self.assertRaises(wire.WireError):
                self.store.submit(self.submission(commit=sha), pack)
            self.assertEqual(self.store.jobs(), [])

    def test_order_alone_does_not_delay_the_other_requested_copies(self):
        g = self.grant(needs={"cores": 1, "gb": 2})
        h = self.grant(needs={"cores": 1, "gb": 2})
        ws = dict(id="ws1", project="test", worktree="work", commit=self.sha,
                  job=g["job"], attempt=1, busy=False)
        self.report(ended(g), attempt(h), workspaces=[ws])
        j = self.submit(after=[dict(job=h["job"], path=None), dict(job=g["job"], path="out")])
        self.assertEqual(self.wait()["keep"], [dict(job=g["job"], attempt=1, path="out")])
        self.report(ended(g, outputs=["out"]), ended(h), workspaces=[ws])
        self.assertEqual(self.states(j), ["granted"])
        [granted] = self.wait()["grants"]
        self.assertEqual([x["job"] for x in granted["inputs"]], [g["job"]])

    def test_recovery_processes_every_attempt_before_settling_a_pending_cancel(self):
        g = self.grant()
        backup = self.store.backup()
        refusal = attempt(g, "refused")
        self.report(refusal)
        self.now += 60
        self.report(refusal)
        [h] = self.wait()["grants"]
        self.open("copy", backup)
        self.store.cancel(g["job"])
        self.report(refusal, attempt(h))
        self.assertEqual(self.wait()["stop"], [[h["job"], h["attempt"]]])
        self.report(ended(h, why="cancelled"))
        self.assertEqual(self.store.job(h["job"])["end"]["why"], "cancelled")

    def test_a_restored_record_learns_that_a_job_was_run_again_already(self):
        g = self.grant()
        backup = self.store.backup()
        short = ended(g, why="room")
        short["end"].update(began=self.now - 20, ended=self.now)
        self.report(short)
        self.now += 130
        self.report(short)
        [h] = self.wait()["grants"]
        self.assertEqual((g["again"], h["again"]), (True, False))
        self.open("copy", backup)
        self.report(attempt(h, "refused"), short)
        self.assertEqual(self.store.job(g["job"])["reruns"], 1)

    def test_final_end_does_not_make_a_restored_log_whole(self):
        g = self.grant()
        j = g["job"]
        e = ended(g, 3)
        self.store.append("one", j, 1, 0, b"abc")
        self.assertEqual(self.report(e)["acked"], [[j, 1]])
        self.open("copy", self.store.backup())
        self.assertEqual(self.report(e)["gaps"], [dict(job=j, attempt=1, at=0)])
        self.store.append("one", j, 1, 0, b"abc")
        self.assertEqual(self.report(e)["acked"], [[j, 1]])

    def test_opening_an_unreported_machine_cannot_bypass_recovery(self):
        self.store.machine(dict(name="two", projects="all", state="out"))
        self.store.recover()
        self.generation = self.store.top()["generation"]
        self.store.machine({"state": "open"}, "two")
        j = self.submit()
        self.report()
        self.assertEqual(self.states(j), ["queued"])
        self.report(machine="two")
        self.assertEqual(self.states(j), ["granted"])


class TestPlacementAndRecovery(Pool):
    def open(self, *args):
        super().open(*args)
        self.store.planner = plan

    def workspace(self, g):
        return dict(id="ws1", project="test", worktree="work", commit=self.sha,
                    job=g["job"], attempt=g["attempt"], busy=False)

    def test_delayed_first_report_of_an_unseen_boot_cannot_fence(self):
        self.report(incarnation="live/store", seq=1000)
        j = self.submit()
        [g] = self.wait(inc="live/store")["grants"]
        self.report(incarnation="intervening/store", seq=900)
        self.assertEqual(self.wait(inc="live/store")["grants"], [g])
        self.report(ended(g), incarnation="live/store", seq=1001)
        self.assertEqual(self.store.job(j)["end"]["exit"], 0)

    def test_runner_store_changes_only_by_safe_renewal(self):
        with self.assertRaises(wire.WireError) as error:
            self.report(incarnation="boot/other")
        self.assertEqual((error.exception.status, error.exception.code), (409, "machine-changed"))
        renew = dict(name="one", renew=True)
        with self.assertRaises(wire.WireError) as error:
            self.store.machine(renew)
        self.assertEqual((error.exception.status, error.exception.code), (409, "machine-in-use"))
        g = self.grant()
        self.store.machine({"state": "out"}, "one")
        self.now += 46
        with self.assertRaises(wire.WireError):
            self.store.machine(renew)
        self.assertEqual(self.store.authenticate(self.runner, "runner"), "one")
        self.report(ended(g))
        self.assertIn("token", self.store.machine(renew))
        self.store.machine({"state": "open"}, "one")
        j = self.submit()
        self.assertEqual(self.states(j), ["queued"])
        self.report(incarnation="boot/other", seq=1)
        self.assertEqual(self.wait(inc="boot/other")["grants"][0]["job"], j)

    def test_restore_cannot_skip_a_runner_that_can_have_a_grant(self):
        self.store.machine({"state": "out"}, "one")
        self.store.backup()
        self.store.machine({"state": "open"}, "one")
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        a, b = self.submit(on="one"), self.submit(on="two")
        for j in (a, b):
            self.assertEqual(self.store.job(j)["reason"]["kind"], "recover")
        copy = self.store.backup()
        self.assertEqual(self.states(a, b), ["granted", "granted"])
        [g], [h] = self.wait()["grants"], self.wait("two")["grants"]
        self.open("copy", copy)
        self.report(ended(h), machine="two")
        self.assertEqual(self.store.top()["recover"]["waiting_for"], ["one"])
        self.report(ended(g))
        self.assertEqual(self.states(a, b), ["finished", "finished"])

    def test_failed_or_in_flight_copy_cannot_release_a_later_renewal(self):
        self.store.backup()
        self.now += 46
        self.store.machine(dict(name="one", renew=True))
        self.report(incarnation="boot/other", seq=1)
        j = self.submit()
        self.assertEqual(self.states(j), ["queued"])
        with self.assertRaises(ConnectionError):
            with self.store.backup_file():
                raise ConnectionError()
        self.assertEqual(self.states(j), ["queued"])
        with self.store.backup_file() as (_, copy):
            self.store.machine(dict(state="out"), "one")
            self.store.machine(dict(state="open"), "one")
        self.store.copy_is_safe(copy)
        self.assertEqual(self.states(j), ["queued"])
        self.store.backup()
        self.assertEqual(self.states(j), ["granted"])

    def test_a_machine_told_the_address_of_a_restored_record_keeps_its_token(self):
        token = self.store.machine(dict(name="three", projects="all"))["token"]
        self.report(machine="three")
        self.open("copy", self.store.backup())
        self.assertNotIn("token", self.store.machine(dict(name="three", renew=True, holds=wire.digest(token), projects="all")))
        self.assertIn("three", self.store.top()["recover"]["waiting_for"])
        with self.assertRaises(wire.WireError):
            self.store.machine(dict(name="three", renew=True, holds=wire.digest("other")))

    def test_recovery_cannot_renew_a_runner_before_it_reports(self):
        self.open("copy", self.store.backup())
        with self.assertRaises(wire.WireError) as error:
            self.store.machine(dict(name="one", renew=True))
        self.assertEqual(error.exception.code, "machine-in-use")
        self.store.lost("one")
        self.assertIn("token", self.store.machine(dict(name="one", renew=True)))

    def test_preparing_can_already_have_begun_at_recovery(self):
        g = self.grant()
        self.open("copy", self.store.backup())
        self.report(attempt(g, "preparing", began=None))
        self.assertFalse(self.wait()["stop"])
        self.report(attempt(g))
        self.assertFalse(self.wait()["stop"])
        self.store.cancel(g["job"])
        self.assertEqual(self.wait()["stop"], [[g["job"], 1]])

    def test_late_signed_end_attached_even_when_lost_while_still_queued(self):
        self.store.machine({"state": "draining"}, "one")
        j = self.submit()
        copy = self.store.backup()
        self.store.machine({"state": "open"}, "one")
        [g] = self.wait()["grants"]
        self.open("copy", copy)
        self.store.lost("one")
        self.assertEqual(self.states(j), ["lost"])
        e = ended(g, 4)
        self.assertTrue(self.report(e)["gaps"])
        self.store.append("one", j, 1, 0, b"done")
        self.assertEqual(self.report(e)["acked"], [[j, 1]])
        view, log, *_ = self.store.log(j, 0)
        self.assertEqual((view["state"], view["attempt"], view["end"], log), ("lost", 1, e["end"], b"done"))

    def test_invalid_submission_cannot_poison_later_reports(self):
        g = self.grant()
        self.store.recover()
        self.generation = self.store.top()["generation"]
        for fields in (dict(limit_s="30m"), dict(limit_s=0), dict(limit_s=True), dict(limit_s=-1),
                       dict(limit_s=float("inf")), dict(name=["bad"]), dict(background="no"),
                       dict(worktree=None), dict(needs=dict(gpu="yes")), dict(on=[])):
            with self.subTest(fields=fields), self.assertRaises((ValueError, wire.WireError)):
                self.submit(after=[dict(job=g["job"], path=None)], **fields)
        self.report(ended(g))
        self.assertIsNone(self.store.top()["recover"])

    def test_impossible_even_before_an_input_or_a_recovery_report(self):
        g = self.grant()
        for recovering in (False, True):
            if recovering:
                self.store.recover()
                self.generation = self.store.top()["generation"]
            with self.subTest(recovering=recovering):
                with self.assertRaises(wire.WireError) as error:
                    self.submit(needs=dict(cores=20), after=[dict(job=g["job"], path=None)])
                self.assertEqual(error.exception.code, "none-fits")
        self.report(ended(g))

    def test_a_project_no_machine_takes_jobs_of_is_refused(self):
        self.store.machine({"projects": ["a/other"]}, "one")
        with self.assertRaises(wire.WireError) as error:
            self.store.submit(self.submission(commit="1" * 40), b"")        # said before its source is asked for
        self.assertEqual(error.exception.code, "none-fits")
        with self.assertRaises(wire.WireError) as error:
            self.submit()
        self.assertEqual(error.exception.code, "none-fits")
        self.assertIn("takes no jobs of", str(error.exception))

    def test_a_machine_that_is_gone_is_no_place_for_a_new_job(self):
        g = self.grant()
        with self.assertRaises(wire.WireError) as error:
            self.store.machine({"state": "gone"}, "one")
        self.assertEqual(error.exception.code, "machine-in-use")
        self.report(ended(g))
        self.store.machine({"state": "gone"}, "one")
        with self.assertRaises(wire.WireError) as error:
            self.submit()
        self.assertEqual(error.exception.code, "none-fits")
        self.store.machine(dict(name="one", state="open"))
        self.report()
        self.grant()

    def test_continuation_cannot_copy_over_the_checkout(self):
        g = self.grant()
        with self.assertRaises((ValueError, wire.WireError)):
            self.submit(**{"in": g["job"]}, after=[dict(job=g["job"], path="bin")])
        j = self.submit(**{"in": g["job"]}, after=[dict(job=g["job"], path=None)])
        self.report(ended(g), workspaces=[self.workspace(g)])
        self.assertEqual(self.states(j), ["granted"])

    def test_planner_priority_decides_which_continuation_takes_the_workspace(self):
        g = self.grant()
        self.report(ended(g), workspaces=[self.workspace(g)])
        self.store.machine({"state": "draining"}, "one")
        a, b = [self.submit(background=background, **{"in": g["job"]}) for background in (True, False)]
        self.store.machine({"state": "open"}, "one")
        self.assertEqual(self.states(a, b), ["queued", "granted"])
        self.assertEqual(self.store.job(a)["reason"]["holders"], [b])

    def test_an_output_asked_for_under_a_resubmission_s_number_is_kept(self):
        copy = self.store.backup()
        body = self.submission()
        self.store.submit(body, self.pack)
        [g] = self.wait()["grants"]
        self.open("copy", copy)
        alias = self.store.submit(body, self.pack)["id"]
        self.store.ticket(alias, "out")
        self.report(ended(g), workspaces=[self.workspace(g)])
        self.assertNotEqual(alias, g["job"])
        self.assertEqual(self.wait()["keep"], [dict(job=g["job"], attempt=1, path="out")])
        self.assertIn(("one", self.workspace(g)["id"]), self.store._holds())

    def test_continuation_grant_names_the_imported_predecessor_and_preserves_the_request(self):
        copy = self.store.backup()
        body = self.submission()
        original = self.store.submit(body, self.pack)["id"]
        [g] = self.wait()["grants"]
        self.open("copy", copy)
        alias = self.store.submit(body, self.pack)["id"]
        cont = self.submission(**{"in": alias})
        j = self.store.submit(cont, b"")["id"]
        self.report(ended(g), workspaces=[self.workspace(g)])
        [h] = self.wait()["grants"]
        self.assertEqual(h["submission"]["in"], original)
        self.assertEqual(self.store.submit(cont, b"")["id"], j)
        self.open("again", copy)
        # A second restore may already have used the old alias for a different job.
        other = self.submit(name="unrelated", background=True)
        self.assertEqual(other, alias)
        self.report(ended(g), attempt(h, "refused", job_fault=True), workspaces=[self.workspace(g)])
        self.assertEqual(self.store.job(other)["name"], "unrelated")
        self.assertEqual(self.store.submit(cont, b"")["id"], j)
        retry = next(g for g in self.wait()["grants"] if g["job"] == j)
        self.assertEqual(retry["submission"]["in"], original)

    def test_extreme_but_finite_limit_cannot_overflow_a_deferred_forecast(self):
        g = self.grant()
        j = self.submit(limit_s=1e308, name="long", after=[dict(job=g["job"], path=None)])
        self.report(ended(g), now=dict(self.store.machines()[0]["now"], load_cores=20))
        self.assertEqual(self.states(g["job"], j), ["finished", "granted"])

    def test_one_worker_refusal_tries_the_other_one(self):
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        g = self.grant()
        self.report(attempt(g, "refused", why="supervisor unavailable"))
        self.assertEqual(self.store.job(g["job"])["machine"], "two")

    def test_only_worker_retries_with_bounded_backoff_not_on_each_report(self):
        g = self.grant()
        for delay in (60, 120, 240, 480, 600, 600):
            refused = attempt(g, "refused", why="supervisor unavailable")
            self.report(refused)
            j = self.store.job(g["job"])
            self.assertEqual(j["state"], "queued")
            self.assertEqual(j["reason"]["until"], self.now + delay)
            self.assertIn("supervisor", j["reason"]["text"])
            self.now += delay - 1
            self.report(refused)
            self.assertFalse(self.wait()["grants"])
            self.now += 1
            self.store.tick()
            [g] = self.wait()["grants"]

    def test_forgotten_output_finishes_a_keep_and_a_waiting_consumer(self):
        g = self.grant()
        ws = [self.workspace(g)]
        self.report(ended(g, outputs=["out"]), workspaces=ws)
        j = self.submit(after=[dict(job=g["job"], path="other")])
        self.assertEqual(self.states(j), ["queued"])
        self.report(dict(job=g["job"], attempt=1, not_kept={"other": "forgotten", "out": "expired"}),
                    full=False, workspaces=ws)
        self.assertEqual(self.states(j), ["lost"])
        self.assertIn("forgotten", self.store.job(j)["why"])
        self.assertFalse(self.store.job(g["job"])["outputs"])
        self.assertFalse(self.wait()["reserved"])
        self.assertFalse(self.wait()["keep"])
        for path in ("out", "other"):
            with self.assertRaises(wire.WireError) as error:
                self.store.ticket(g["job"], path)
            self.assertEqual(error.exception.status, 410)

    def test_decision_history_records_transitions_not_heartbeats(self):
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        g = self.grant()
        j = self.submit(on="one")
        for _ in range(5):
            self.now += 5
            self.report()
            self.store.tick()
        self.store.machine({"state": "draining"}, "one")
        self.report(ended(g))
        self.store.machine({"state": "open"}, "one")
        decisions = list(self.store.db.execute("SELECT job,decision FROM decisions ORDER BY rowid"))
        self.assertEqual([d["machine"] for d in decisions[0][1]["alternatives"]], ["two"])
        self.assertEqual([d["reason"]["kind"] if d["reason"] else d["machine"] for n, d in decisions if n == j],
                         ["memory", "local-rule", "one"])

    def test_a_wait_is_written_down_when_its_kind_changes_and_else_now_and_then(self):
        self.grant()
        j = self.submit(on="one")
        said = lambda: self.store.db.execute("SELECT count(*) FROM decisions WHERE job=?", (j,)).fetchone()[0]     # noqa: E731
        holders, told = itertools.count(100), said()
        self.store.planner = lambda now, jobs, machines, history: [
            Decision(j, reason=dict(kind=("memory", "cores")[next(holders) % 2], machine="one", holders=[next(holders)], until=None, text="held"))]
        for _ in range(130):
            self.now += 5
            self.report()
            self.store.tick()
        self.assertEqual(said() - told, 2)
        self.now += 15 * 86400
        self.store.expired()
        self.assertEqual(said(), 0)

    def test_only_what_changes_something_plans_and_wakes(self):
        g = self.grant()
        planned, woken = [], []
        planner, self.store.planner = self.store.planner, lambda *a: planned.append(1) or planner(*a)
        self.store.changed.notify_all = lambda: woken.append(1)
        self.submit(on="one")
        for item, news in ((attempt(g), 1), (attempt(g), 0), (attempt(g, use={"cores": 3}), 0), (ended(g), 1)):
            planned.clear()
            woken.clear()
            self.now += 1
            self.report(item)
            self.assertEqual((len(planned), len(woken)), (news, news), item["state"])

    def test_new_copy_during_recovery_cannot_drop_a_report_it_still_needs(self):
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        self.open("copy", self.store.backup())
        self.store.machine({"state": "out"}, "one")
        self.open("again", self.store.backup())
        self.report(machine="two")
        self.assertEqual(self.store.top()["recover"]["waiting_for"], ["one"])
        self.report()
        self.assertIsNone(self.store.top()["recover"])

    def test_a_declared_loss_can_renew_while_other_machines_still_owe_reports(self):
        g = self.grant()
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        self.open("copy", self.store.backup())
        self.store.lost("one")
        self.assertIn("token", self.store.machine(dict(name="one", renew=True)))
        self.report(machine="two")
        self.assertEqual(self.states(g["job"]), ["lost"])

    def test_queued_job_that_stops_fitting_keeps_its_place(self):
        self.store.machine({"state": "draining"}, "one")
        j = self.submit(needs=dict(cores=8))
        self.report(facts=dict(os="linux", cores=4, gb=12, reserve_gb=2, gpus=[]))
        self.assertEqual(self.store.job(j)["reason"]["kind"], "none-fits")
        self.store.machine({"state": "open"}, "one")
        self.report()
        self.assertEqual(self.states(j), ["granted"])

    def test_a_continuation_of_a_running_command_is_already_pinned(self):
        g = self.grant()
        self.report(attempt(g))
        self.store.machine(dict(name="two", projects="all"))
        self.report(machine="two")
        with self.assertRaises(wire.WireError) as error:
            self.submit(**{"in": g["job"]}, on="two")
        self.assertEqual(error.exception.code, "none-fits")

    def test_expired_output_cannot_start_a_waiting_consumer(self):
        g = self.grant()
        self.report(ended(g, outputs=["old"]))
        self.store.machine({"state": "draining"}, "one")
        j = self.submit(after=[dict(job=g["job"], path="old")])
        self.report(ended(g, not_kept={"old": "expired"}))
        self.assertEqual(self.states(j), ["lost"])
        self.assertIn("expired", self.store.job(j)["why"])
        with self.assertRaises(wire.WireError) as error:
            self.store.ticket(g["job"], "old")
        self.assertEqual(error.exception.status, 410)
