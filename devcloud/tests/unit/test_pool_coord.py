"""A grant may have arrived even if neither side heard the answer."""

import itertools
import pathlib
import subprocess
import tempfile
import unittest

import _path  # noqa: F401
from pool import wire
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
        self.assertTrue(self.store.source("one", "test", self.sha, []).startswith(b"PACK"))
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
        self.assertEqual(self.states(g["job"]), ["lost"])
        self.report(ended(h), incarnation="another/store")
        job = self.store.job(g["job"])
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
        [h] = self.wait()["grants"]
        self.open("copy", backup)
        self.store.cancel(g["job"])
        self.report(refusal, attempt(h))
        self.assertEqual(self.wait()["stop"], [[h["job"], h["attempt"]]])
        self.report(ended(h, why="cancelled"))
        self.assertEqual(self.store.job(h["job"])["end"]["why"], "cancelled")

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
