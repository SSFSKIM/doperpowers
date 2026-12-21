#!/usr/bin/env python3
"""A thread's own checklist (`sminos mine`, sminos_mine.py; the thread checklist spec,
docs/doperpowers/specs/2026-12-21-thread-checklist-design.md, acceptance items 1, 2, 3, 4's store side and 7):
the verbs and their lines, whose list a write lands on through a real hand-off (the job's own record while it is
provisional, then the thread that absorbed it), the read-only read of another thread, the compaction's text, the
nudge's status and the hourly duty's retention.

Hermetic: HOME and SMINOS_HOME are temporary and fresh for each test (test_threads.Machine); sessions are `sleep`
processes with engine records. Run: python3 -B sminos/tests/test_mine.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import subprocess
import sys
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import Sessions, records, sminos, threads  # noqa: E402

mine = sminos.sibling_module("sminos_mine")


class MineCase(Sessions):
    def mine(self, sid, *argv):
        """`sminos mine <argv>` as the session `sid` runs it: (exit, stdout + stderr)."""
        env = {"CLAUDE_CODE_SESSION_ID": sid} if sid else {}
        with mock.patch.dict(os.environ, env):
            if not sid:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            return self.cli("mine", *argv)

    def ok(self, sid, *argv):
        code, out = self.mine(sid, *argv)
        self.assertEqual(code, 0, out)
        return out

    def file_of(self, tid):
        return mine.path_of(tid)

    def text(self, tid):
        with open(self.file_of(tid)) as f:
            return f.read()


class VerbsTest(MineCase):
    def test_add_start_done_and_list_print_the_binding_lines(self):
        sid, _, tid = self.member(name="porter")
        self.assertEqual(self.ok(sid, "add", "Port reader", "Write golden tests"),
                         "#1 [pending] Port reader\n#2 [pending] Write golden tests\n")
        self.assertEqual(self.ok(sid, "start", "1"), "#1 [in_progress] Port reader\n")
        self.assertEqual(self.ok(sid, "list"), "#1 [in_progress] Port reader\n#2 [pending] Write golden tests\n")
        self.ok(sid, "done", "1")
        self.assertEqual(self.ok(sid, "list"), "#2 [pending] Write golden tests\n")
        self.assertEqual(self.ok(sid, "list", "--all"), "#2 [pending] Write golden tests\n#1 [done] Port reader\n")
        self.assertTrue(os.path.exists(self.file_of(tid)))

    def test_notes_drop_edit_and_ids_never_reused(self):
        sid, _, _ = self.member(name="noter")
        self.ok(sid, "add", "a", "b", "--note", "checkpoint: half")
        self.ok(sid, "drop", "#2", "--note", "superseded")
        self.ok(sid, "edit", "1", "--subject", "a, renamed")
        self.assertEqual(self.ok(sid, "list", "--all", "--notes"),
                         "#1 [pending] a, renamed \u2014 checkpoint: half\n#2 [dropped] b \u2014 superseded\n")
        self.ok(sid, "edit", "1", "--note", "")
        self.assertEqual(self.ok(sid, "list", "--notes"), "#1 [pending] a, renamed\n")
        self.assertEqual(self.ok(sid, "add", "c"), "#3 [pending] c\n", "a dropped id is not reused")

    def test_refusals_write_nothing(self):
        sid, _, tid = self.member(name="refuser")
        self.ok(sid, "add", "one")
        self.ok(sid, "add", "two")
        self.ok(sid, "done", "2")
        before = self.text(tid)
        for argv, code in ((("done", "1", "9"), 3), (("start", "1", "2"), 3), (("add", ""), 2), (("add", "two\nlines"), 2),
                           (("start", "x"), 2), (("edit", "1"), 2), (("bogus",), 2), ((), 2)):
            with self.subTest(argv=argv):
                got, out = self.mine(sid, *argv)
                self.assertEqual(got, code, out)
                self.assertEqual(len(out.strip().splitlines()), 1, "one line says why")
        self.assertEqual(self.text(tid), before)

    def test_a_session_of_no_thread_and_no_session_are_refused(self):
        lane_b, _ = self.session()
        records.set_controller(lane_b, "B")
        for sid in (lane_b, None):
            with self.subTest(session=bool(sid)):
                code, out = self.mine(sid, "add", "x")
                self.assertEqual(code, 3, out)
        self.assertFalse(os.path.isdir(mine.store_dir()) and os.listdir(mine.store_dir()))

    def test_a_list_that_does_not_read_is_an_error_never_empty(self):
        sid, _, tid = self.member(name="broken")
        self.ok(sid, "add", "x")
        with open(self.file_of(tid), "w") as f:
            f.write("{not json")
        code, out = self.mine(sid, "list")
        self.assertEqual(code, 1, out)
        code, out = self.mine(sid, "add", "y")
        self.assertEqual(code, 1, out)

    def test_help_names_the_verbs(self):
        code, out = self.cli("mine", "--help")
        self.assertEqual(code, 0)
        self.assertIn("sminos mine", out)
        self.assertIn("list [--all] [--notes] [@thread]", out)


class OthersTest(MineCase):
    def test_another_thread_reads_a_list_read_only_and_writes_only_its_own(self):
        a, _, ta = self.member(name="first")
        b, _, tb = self.member(name="second")
        self.ok(a, "add", "Port reader", "Write golden tests")
        self.assertEqual(self.ok(b, "list"), "", "a session of another thread reads an empty list")
        self.assertEqual(self.ok(b, "list", "@first"), "#1 [pending] Port reader\n#2 [pending] Write golden tests\n")
        self.assertEqual(self.ok(b, "list", "@" + ta), "#1 [pending] Port reader\n#2 [pending] Write golden tests\n")
        code, out = self.mine(b, "done", "2")
        self.assertEqual(code, 3, "no #2 in the caller's own list: " + out)
        self.assertEqual(self.ok(a, "list"), "#1 [pending] Port reader\n#2 [pending] Write golden tests\n")
        self.assertFalse(os.path.exists(self.file_of(tb)))
        code, out = self.mine(b, "list", "@no-such-thread")
        self.assertEqual(code, 4, out)


class HandOffTest(MineCase):
    """test_threads' LateHandOff: the job joins first, under a record of its own, and the engine's hand-off record
    comes after; its own hook made that record (a reconciliation here), its process young."""

    def young(self, sid):
        """The job's engine record carries its start, as the engine's does: a process started now."""
        for proc in self.procs:
            path = self.peer_path(proc.pid)
            if os.path.exists(path):
                with open(path) as f:
                    rec = json.load(f)
                if rec.get("sessionId") == sid:
                    self.peer_set(proc, startedAt=int(time.time() * 1000) - 2000)

    def test_a_provisional_job_is_refused_then_writes_the_predecessors_list_once_absorbed(self):
        old, oproc, tid = self.member(name="keeper")
        self.ok(old, "add", "Port reader", "Write golden tests")
        self.ok(old, "edit", "1", "--note", "started on the reader")
        self.ok(old, "start", "1")
        job = str(uuidlib.uuid4())
        self.session(kind="bg", sid=job, name="keeperjob")
        self.reconcile()
        self.young(job)
        theirs = threads.thread_of(job)
        self.assertEqual((theirs["opened"], theirs["sessions"]), ("human", [job]), "the job's own record first")
        # The bound as shipped (120 s): the suite's runner shortens the poll it is made of.
        with mock.patch.dict(os.environ, {"SMINOS_UUID_POLL": "30", "SMINOS_POLL_INTERVAL": "2"}):
            code, out = self.mine(job, "add", "stray")
            self.assertEqual(code, 3, out)
            self.assertIn("not yet absorbed", out)
            self.assertFalse(os.path.exists(self.file_of(theirs["thread"])), "nothing written for the job's own record")
            self.assertEqual(self.ok(job, "status", "--session", job, "--json").strip(),
                             json.dumps({"v": 1, "settled": False, "open": 0, "cli": False}))
        # The engine's hand-off record, late; the old process exits; the reconciliation absorbs the job's record.
        self.handoff_transcript(old, job)
        self.end(oproc)
        self.reconcile()
        self.assertEqual(threads.get(tid)["current"], job)
        self.assertEqual(self.ok(job, "list", "--notes"),
                         "#1 [in_progress] Port reader \u2014 started on the reader\n#2 [pending] Write golden tests\n")
        self.assertEqual(self.ok(job, "done", "1"), "#1 [done] Port reader\n")
        self.assertEqual(self.ok(job, "list"), "#2 [pending] Write golden tests\n")
        code, out = self.mine(old, "add", "from the former session")
        self.assertEqual(code, 3, out)
        self.assertIn("former session", out)
        other, _, _ = self.member(name="bystander")
        self.assertEqual(self.ok(other, "list"), "")

    def test_a_job_an_exited_predecessor_hands_on_stays_provisional_past_the_bound(self):
        """The reconciliation that absorbs it may come late: the transcript's hand-off, not the job's age, decides."""
        old, oproc, tid = self.member(name="slowpoke")
        job = str(uuidlib.uuid4())
        _, jproc = self.session(kind="bg", sid=job, name="slowjob")
        self.reconcile()
        self.peer_set(jproc, startedAt=int(time.time() * 1000) - 3600 * 1000)   # an hour old: past the bound
        self.assertEqual(self.ok(job, "add", "its own, before any hand-off"), "#1 [pending] its own, before any hand-off\n")
        self.handoff_transcript(old, job)
        self.end(oproc)
        code, out = self.mine(job, "add", "stray")
        self.assertEqual(code, 3, out)
        self.assertIn("not yet absorbed", out)

    def test_an_open_absorption_on_the_thread_is_unsettled(self):
        old, _, tid = self.member(name="absorbing")
        job = str(uuidlib.uuid4())
        path = threads._human_path(tid)
        with open(path) as f:
            raw = json.load(f)
        raw["current"], raw["sessions"] = job, raw["sessions"] + [job]
        raw["pending"] = {"id": "e" * 32, "op": "absorb", "at": sminos.now(), "project": self.p.id, "events": []}
        with open(path, "w") as f:
            json.dump(raw, f)
        threads._FILES.clear()
        sminos.forget_caches()
        self.assertEqual(threads.thread_of(job, fresh=True)["thread"], tid)
        code, out = self.mine(job, "add", "early")
        self.assertEqual(code, 3, out)
        self.assertIn("still being recorded", out)
        self.assertFalse(os.path.exists(self.file_of(tid)))

    def test_an_absorption_begun_while_the_writer_waited_writes_nothing(self):
        """Both records present, the absorbing one's entry open, the job's own not yet reserved."""
        old, _, tid = self.member(name="absorber")
        job = str(uuidlib.uuid4())
        _, jproc = self.session(kind="bg", sid=job, name="lonejob")
        self.reconcile()
        self.peer_set(jproc, startedAt=int(time.time() * 1000) - 3600 * 1000)
        theirs = threads.thread_of(job)["thread"]
        self.assertNotEqual(theirs, tid)
        self.ok(job, "add", "its own")
        before = self.text(theirs)
        path = threads._human_path(tid)
        with open(path) as f:
            raw = json.load(f)
        raw["current"], raw["sessions"] = job, raw["sessions"] + [job]
        raw["pending"] = {"id": "f" * 32, "op": "absorb", "at": sminos.now(), "project": self.p.id, "events": []}
        with open(path, "w") as f:
            json.dump(raw, f)
        threads._FILES.clear()
        sminos.forget_caches()
        with self.assertRaises(mine.Refused) as got:
            mine.change(theirs, job, lambda s: s["items"].clear())
        self.assertEqual(got.exception.code, 3)
        self.assertEqual(self.text(theirs), before)

    def test_a_woken_threads_own_process_is_no_provisional_occupant(self):
        sid, proc, tid = self.member(name="sleeper")
        rec = threads.get(tid)
        self.assertTrue(threads.absorbable(rec, sid))
        self.peer_set(proc, kind="bg", startedAt=int(time.time() * 1000))
        # Its record is older than its process (the wake resumed it): the rule's created-vs-started check.
        path = os.path.join(threads.store_dir(), tid + ".json")
        with open(path) as f:
            raw = json.load(f)
        raw["created"] = "2026-01-01T00:00:00Z"
        with open(path, "w") as f:
            json.dump(raw, f)
        sminos.forget_caches()
        threads._FILES.clear()
        self.assertEqual(self.ok(sid, "add", "x"), "#1 [pending] x\n")


class RemindStatusTest(MineCase):
    def test_remind_prints_the_header_and_open_items_or_nothing(self):
        sid, _, _ = self.member(name="compactor")
        self.assertEqual(self.ok(None, "remind", "--session", sid), "")
        self.ok(sid, "add", "a", "b")
        self.ok(sid, "start", "2")
        self.assertEqual(self.ok(None, "remind", "--session", sid),
                         "Your thread's checklist (task mine), open items:\n#1 [pending] a\n#2 [in_progress] b\n")
        self.ok(sid, "done", "1", "2")
        self.assertEqual(self.ok(None, "remind", "--session", sid), "")
        self.assertEqual(self.ok(None, "remind", "--session", str(uuidlib.uuid4())), "")

    def test_status_answers_settled_open_and_whether_task_has_mine(self):
        sid, _, _ = self.member(name="nudged")
        self.ok(sid, "add", "a")
        plugin = os.path.join(self.home, "task-plugin")
        os.makedirs(os.path.join(plugin, "cli"))
        installed = os.path.join(os.environ["HOME"], ".claude", "plugins")
        os.makedirs(installed, exist_ok=True)
        with open(os.path.join(installed, "installed_plugins.json"), "w") as f:
            json.dump({"version": 2, "plugins": {"task@doperpowers": [{"scope": "user", "installPath": plugin}]}}, f)
        status = lambda: json.loads(self.ok(None, "status", "--session", sid, "--json"))  # noqa: E731
        self.assertEqual(status(), {"v": 1, "settled": True, "open": 1, "cli": False}, "an older task: no mine")
        open(os.path.join(plugin, "cli", "mine.py"), "w").close()
        self.assertEqual(status(), {"v": 1, "settled": True, "open": 1, "cli": False}, "no launcher that runs")
        os.makedirs(os.path.join(plugin, "bin"))
        with open(os.path.join(plugin, "bin", "task"), "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(os.path.join(plugin, "bin", "task"), 0o755)
        self.assertEqual(status(), {"v": 1, "settled": True, "open": 1, "cli": True})


class RetentionTest(MineCase):
    def test_an_ended_thread_keeps_its_list_and_next_id_through_the_duty_and_its_return(self):
        sid, proc, tid = self.member(name="ender")
        self.ok(sid, "add", "a", "b")
        self.ended_by_its_process(sid, proc)
        self.assertTrue(threads.record_ended(threads.get(tid)))
        self.assertEqual(mine.hourly(), [])
        self.assertTrue(os.path.exists(self.file_of(tid)), "an ended thread's list is kept")
        # Its human reopens it: the same session runs again and the thread returns.
        _, again = self.session(sid=sid)
        self.reconcile()
        self.assertFalse(threads.record_ended(threads.get(tid)))
        self.assertEqual(mine.hourly(), [])
        self.assertEqual(self.ok(sid, "list"), "#1 [pending] a\n#2 [pending] b\n")
        self.assertEqual(self.ok(sid, "add", "c"), "#3 [pending] c\n")

    def test_a_purged_threads_list_is_gone_after_the_duty_and_an_unreadable_record_keeps_it(self):
        sid, _, tid = self.member(name="purged")
        self.ok(sid, "add", "a")
        path = threads._human_path(tid)
        with open(path) as f:
            whole = f.read()
        with open(path, "w") as f:
            f.write("{torn")
        threads._FILES.clear()
        sminos.forget_caches()
        problems = mine.hourly()
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(os.path.exists(self.file_of(tid)), "a record that does not read is never a purge")
        os.unlink(path)
        threads._FILES.clear()
        sminos.forget_caches()
        self.assertEqual(mine.hourly(), [])
        self.assertFalse(os.path.exists(self.file_of(tid)))
        self.assertFalse(os.path.exists(mine.lock_of(tid)))
        self.assertIsNotNone(whole)

    def test_a_writer_whose_thread_was_purged_meanwhile_resurrects_nothing(self):
        sid, _, tid = self.member(name="late-writer")
        self.ok(sid, "add", "a")
        # The duty deleted the record and the file between this writer's resolution and its lock.
        os.unlink(threads._human_path(tid))
        os.unlink(self.file_of(tid))
        threads._FILES.clear()
        sminos.forget_caches()
        with self.assertRaises(mine.Refused) as got:
            mine.change(tid, sid, lambda s: s["items"].append({"id": 9}))
        self.assertEqual(got.exception.code, 3)
        self.assertFalse(os.path.exists(self.file_of(tid)), "nothing resurrected")

    def test_a_writer_whose_thread_moved_on_while_it_waited_writes_nothing(self):
        sid, _, tid = self.member(name="waited")
        self.ok(sid, "add", "a")
        before = self.text(tid)
        path = threads._human_path(tid)
        with open(path) as f:
            raw = json.load(f)
        successor = str(uuidlib.uuid4())
        raw["current"], raw["sessions"] = successor, raw["sessions"] + [successor]
        with open(path, "w") as f:
            json.dump(raw, f)
        threads._FILES.clear()
        sminos.forget_caches()
        with self.assertRaises(mine.Refused) as got:
            mine.change(tid, sid, lambda s: s["items"].clear())
        self.assertEqual(got.exception.code, 3)
        self.assertIn("former session", got.exception.message)
        self.assertEqual(self.text(tid), before)


HOOK = os.path.join(os.path.dirname(HERE), "hooks", "smns-mine.sh")


class HookTest(MineCase):
    """smns-mine.sh (D3): the header and the open lines after a compaction, nothing otherwise."""

    def hook(self, sid, source, env=None):
        payload = json.dumps({"session_id": sid, "cwd": self.root, "hook_event_name": "SessionStart",
                              "source": source})
        e = {k: v for k, v in os.environ.items() if k not in ("SMNS_INTERNAL", "CLAUDE_PLUGIN_ROOT")}
        e.update(env or {})
        done = subprocess.run([HOOK], input=payload, capture_output=True, text=True, env=e, timeout=60)
        return done.returncode, done.stdout

    def test_a_compaction_brings_the_open_items_and_nothing_else_does(self):
        sid, _, _ = self.member(name="hooked")
        self.assertEqual(self.hook(sid, "compact"), (0, ""), "no checklist on the machine")
        self.ok(sid, "add", "Port reader", "Write golden tests")
        self.ok(sid, "start", "1")
        self.assertEqual(self.hook(sid, "compact"), (0, "Your thread's checklist (task mine), open items:\n"
                                                       "#1 [in_progress] Port reader\n#2 [pending] Write golden tests\n"))
        for source in ("startup", "resume", "clear", "fork"):
            with self.subTest(source=source):
                self.assertEqual(self.hook(sid, source), (0, ""))
        self.assertEqual(self.hook(sid, "compact", {"SMNS_INTERNAL": "1"}), (0, ""))
        other, _, _ = self.member(name="other")
        self.assertEqual(self.hook(other, "compact"), (0, ""), "another thread's session: its own, empty")
        self.ok(sid, "done", "1", "2")
        self.assertEqual(self.hook(sid, "compact"), (0, ""), "no open items")

    def test_no_checklist_starts_no_python_and_a_failing_cli_prints_nothing(self):
        sid, _, _ = self.member(name="quiet")
        fake = os.path.join(self.home, "fake-root")
        os.makedirs(os.path.join(fake, "skills", "sminos", "scripts"))
        cli = os.path.join(fake, "skills", "sminos", "scripts", "sminos")
        ran = os.path.join(self.home, "ran")
        with open(cli, "w") as f:
            f.write("#!/usr/bin/env bash\ntouch %s\necho partial\nexit 1\n" % ran)
        os.chmod(cli, 0o755)
        self.assertEqual(self.hook(sid, "compact", {"CLAUDE_PLUGIN_ROOT": fake}), (0, ""))
        self.assertFalse(os.path.exists(ran), "no checklists directory: no CLI")
        self.ok(sid, "add", "x")
        self.assertEqual(self.hook(sid, "compact", {"CLAUDE_PLUGIN_ROOT": fake}), (0, ""))
        self.assertTrue(os.path.exists(ran))


if __name__ == "__main__":
    unittest.main()
