#!/usr/bin/env python3
"""The subagents a background move leaves behind (sminos_left_behind): the notice at the moved session's start and
the link a message asks for. Hermetic engine files, and live processes for the sessions that run (test_threads'
Machine); the rows are shaped as Claude Code 2.1.358 wrote them on the two moves that lost five subagents."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import subprocess
import sys
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig  # noqa: E402
from test_threads import sminos as S  # noqa: E402
from test_subagents import Rows, ts  # noqa: E402

L = S.sibling_module("sminos_left_behind")
HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks", "smns-left-behind.sh")


def aid(n):
    return "a%016x" % n


class Moved(Rig):
    def setUp(self):
        super().setUp()
        self.old, self.new = str(uuid.uuid4()), str(uuid.uuid4())
        self.at = int(time.time()) - 40            # when the session moved
        self.main(self.old, [Rows.prompt(self.at - 4000)])
        patch = mock.patch.object(L, "SETTLE_SECONDS", 0)
        patch.start()
        self.addCleanup(patch.stop)

    # ---- the engine's files

    def main(self, sid, rows):
        path = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work", sid + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.writelines(json.dumps({**r, "sessionId": sid}, separators=(",", ":")) + "\n" for r in rows)
        S._TINDEX.at = None
        S._TINDEXES.clear()
        S.forget_caches()
        return path

    def file(self, sid, agent, kind=".jsonl"):
        return os.path.join(self.main(sid, [])[:-len(".jsonl")], "subagents", "agent-%s%s" % (agent, kind))

    def agent(self, n, rows, sid=None, **meta):
        """A subagent of the old session, its rows written there."""
        sid = sid or self.old
        os.makedirs(os.path.dirname(self.file(sid, aid(n))), exist_ok=True)
        with open(self.file(sid, aid(n)), "w") as f:
            f.writelines(json.dumps({"sessionId": sid, **r}, separators=(",", ":")) + "\n" for r in rows)
        with open(self.file(sid, aid(n), ".meta.json"), "w") as f:
            json.dump({"agentType": "general-purpose", "description": "job %d" % n, "spawnDepth": 1, **meta}, f)
        return aid(n)

    def working(self, n, silent=60, **meta):
        """One in the middle of a tool call, silent for `silent` seconds as the session moved."""
        t = self.at - silent
        return self.agent(n, [Rows.prompt(t - 9), Rows.call(t, "t1", "Bash")], **meta)

    def carry(self, agent, old=None, new=None):
        """The engine's own link."""
        for kind in (".jsonl", ".meta.json"):
            here = self.file(new or self.new, agent, kind)
            os.makedirs(os.path.dirname(here), exist_ok=True)
            os.symlink(self.file(old or self.old, agent, kind), here)

    def move(self, old=None, new=None, at=None):
        old, new, at = old or self.old, new or self.new, at or self.at
        self.main(old, [{"type": "cost-state", "totalCostUSD": 1}, {"type": "queue-operation", "timestamp": ts(at - 5)},
                        {"type": "continued-in", "timestamp": ts(at), "continuedInSessionId": new},
                        {"type": "cost-state", "totalCostUSD": 1}])
        self.main(new, [Rows.prompt(at)])

    # ---- the two verbs

    def notice(self, sid=None, **payload):
        sid = sid or self.new
        return L.notice({"session_id": sid, "transcript_path": self.main(sid, []), "source": "fork", "sminos_tools": True,
                         **payload})

    def link(self, agent, sid=None):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid or self.new}):
            code, out = self.cli("left-behind", "link", agent)
        self.assertEqual(code, 0, out)
        answer = json.loads(out)
        return answer["linked"], answer["why"]


class Notice(Moved):
    def test_it_names_those_at_work_that_were_not_carried_and_whose_they_are(self):
        lead, done = self.working(1), self.agent(9, [Rows.reply(self.at - 500)], finished=True, description="the plan")
        child, orphan = self.working(2, parentAgentId=lead), self.working(3, parentAgentId=done)
        carried = self.working(4)
        self.move()
        self.carry(done)
        self.carry(carried)
        text = self.notice()
        self.assertIn('%s "job 1" (yours)' % lead, text)
        self.assertIn('%s "job 2" (started by subagent %s "job 1")' % (child, lead), text)
        self.assertIn('%s "job 3" (started by subagent %s "the plan")' % (orphan, done), text)
        self.assertIn("3 subagents at work then were not carried over", text)
        self.assertNotIn("- " + carried, text)
        self.assertNotIn("- " + done, text)

    def test_none_left_behind_says_nothing(self):
        self.carry(self.working(1))
        self.agent(2, [Rows.reply(self.at - 9)], finished=True)     # finished: the engine links it later
        self.move()
        self.assertEqual(self.notice(), "")

    def test_only_the_moves_own_start_says_it(self):
        self.working(1)
        self.assertEqual(self.notice(), "", "a fork that is no move")
        self.move()
        self.assertEqual(self.notice(sminos_tools=False), "", "no MessageAgent to bring it back with")
        self.assertIn(aid(1), self.notice())

    def test_an_interruption_the_move_made_is_work_and_an_earlier_one_is_not(self):
        cut = "[Request interrupted by user]"
        self.agent(1, [Rows.call(self.at - 90, "t1", "Bash"), Rows.prompt(self.at - 1, cut)])
        self.agent(2, [Rows.call(self.at - 900, "t1", "Bash"), Rows.prompt(self.at - 800, cut)])
        self.agent(3, [Rows.call(self.at - 30, "t1", "Bash"), Rows.prompt(self.at - 20, cut)], stoppedByUser=True)
        self.move()
        self.assertIn(aid(1), self.notice())
        self.assertNotIn(aid(2), self.notice())
        self.assertNotIn(aid(3), self.notice())

    def test_one_the_loop_that_started_it_stopped_is_not_named(self):
        def stop(t, agent):
            return [Rows.call(t, "s-%s" % agent, "TaskStop", {"task_id": agent}), Rows.result(t + 1, "s-%s" % agent)]
        self.working(1, silent=2000)
        cut = [Rows.call(self.at - 90, "t1", "Bash"), Rows.prompt(self.at - 9, "[Request interrupted by user]")]
        self.agent(2, cut)
        lead = self.agent(3, stop(self.at - 1500, aid(4)) + [Rows.reply(self.at - 1400)], finished=True)
        self.working(4, silent=2000, parentAgentId=lead)
        self.main(self.old, stop(self.at - 1500, aid(1)) + stop(self.at - 30, aid(2)))
        self.agent(5, [Rows.prompt(self.at - 300, "go on"), Rows.call(self.at - 200, "t2", "Bash")])
        self.main(self.old, stop(self.at - 1200, aid(5)))      # stopped, then sent a message
        self.move()
        text = self.notice()
        self.assertIn(aid(5), text)
        for n in (1, 2, 4):
            self.assertNotIn(aid(n), text)

    def test_a_revived_one_is_told_by_its_rows_not_by_the_finished_its_meta_kept(self):
        self.working(1, finished=True, revivedAt=ts(self.at - 300))
        self.agent(2, [Rows.reply(self.at - 100)], finished=True, revivedAt=ts(self.at - 300))
        self.move()
        self.assertIn(aid(1), self.notice())
        self.assertNotIn(aid(2), self.notice())

    def test_one_abandoned_long_ago_is_not_named(self):
        self.working(1, silent=2 * 86400)
        self.working(2, silent=3000)        # before the process that moved took the session up
        self.working(3, silent=3300)
        self.main(self.old, [{"type": "cost-state", "totalCostUSD": 1}, Rows.prompt(self.at - 2500, "on again")])
        self.working(4, silent=2000)        # a long command: silent since, in the same process
        self.move()
        text = self.notice()
        self.assertIn(aid(4), text)
        for n in (1, 2, 3):
            self.assertNotIn(aid(n), text)

    def test_a_start_the_old_process_recorded_ends_what_ran_before_it(self):
        for start, named in (("compact", True), ("resume", False)):
            self.old, self.new = str(uuid.uuid4()), str(uuid.uuid4())
            self.main(self.old, [Rows.prompt(self.at - 4000)])
            self.working(1, silent=3000)
            self.main(self.old, [{"type": "attachment", "uuid": "s1", "timestamp": ts(self.at - 2000), "attachment": {
                "type": "hook_success", "hookEvent": "SessionStart", "hookName": "SessionStart:" + start}}])
            self.move()
            self.assertEqual(aid(1) in self.notice(), named, start)

    def test_a_second_move_reads_the_folder_it_left(self):
        first, second = self.working(1), self.working(2)
        self.carry(first)
        self.carry(second)
        self.move(at=self.at - 30)
        last = str(uuid.uuid4())
        self.move(old=self.new, new=last)
        self.carry(first, old=self.new, new=last)
        self.assertIn(second, self.notice(last))
        self.assertNotIn(first, self.notice(last))

    def test_the_hook_prints_it_and_is_silent_otherwise(self):
        self.working(1)
        self.move()
        payload = {"session_id": self.new, "transcript_path": self.main(self.new, []), "source": "fork", "sminos_tools": True}

        def run(**more):
            r = subprocess.run([HOOK], input=json.dumps({**payload, **more.pop("payload", {})}), capture_output=True, text=True,
                               env={**os.environ, **more})
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            return r.stdout
        self.assertIn(aid(1), run())
        self.assertEqual(run(SMNS_INTERNAL="1"), "")
        self.assertEqual(run(payload={"transcript_path": "/nowhere/%s.jsonl" % uuid.uuid4()}), "")


class Restarted(Moved):
    """The same session id in a new process (`claude respawn`, a resume)."""

    def restart(self, sid=None):
        """The old process ended a little before; the new one is recorded and has begun to write."""
        self.main(self.old, [{"type": "cost-state", "totalCostUSD": 1},
                             {"type": "queue-operation", "timestamp": ts(self.at + 3), "operation": "enqueue"}])
        _, proc = self.live(sid=self.old, kind="bg")
        self.peer_set(proc, startedAt=self.at * 1000)
        return proc

    def said(self):
        S.forget_caches()
        return self.notice(self.old, source="resume")

    def test_it_names_only_the_ones_whose_parent_had_ended_its_turn(self):
        waiting = self.agent(1, [Rows.reply(self.at - 200)], finished=True, description="parent")
        child = self.working(2, parentAgentId=waiting)
        grandchild = self.working(3, parentAgentId=child)
        mine = self.working(4)                                   # the engine starts it again, and it its own
        its = self.working(5, parentAgentId=mine)
        self.restart()
        text = self.said()
        self.assertIn("this session's process was restarted, and 2 subagents at work then were not started again", text)
        self.assertIn('%s "job 2" (started by subagent %s "parent")' % (child, waiting), text)
        self.assertIn("- " + grandchild, text)
        self.assertNotIn("- " + mine, text)
        self.assertNotIn("- " + its, text)

    def test_one_that_goes_on_or_was_told_of_is_not_named(self):
        parent = self.agent(1, [Rows.reply(self.at - 200)], finished=True)
        going, told, over = (self.working(n, parentAgentId=parent) for n in (2, 3, 4))
        self.restart()
        with open(self.file(self.old, going), "a") as f:
            f.write(json.dumps({**Rows.result(self.at + 5, "t1"), "sessionId": self.old}) + "\n")
        self.main(self.old, [{"type": "queue-operation", "operation": "enqueue", "timestamp": ts(self.at + 4),
                              "content": "<task-notification>\n<task-id>%s</task-id>" % told}])
        text = self.said()
        self.assertIn("- " + over, text)
        self.assertNotIn(going, text)
        self.assertNotIn(told, text)

    def test_what_was_told_of_it_before_the_restart_hides_nothing(self):
        parent = self.agent(1, [Rows.reply(self.at - 200)], finished=True)
        again = self.working(2, parentAgentId=parent)
        self.main(self.old, [{"type": "queue-operation", "operation": "enqueue", "timestamp": ts(self.at - 900),
                              "content": "<task-notification>\n<task-id>%s</task-id>" % again}])
        self.restart()
        self.assertIn(again, self.said())

    def test_it_is_said_at_one_restart_and_not_the_next(self):
        parent = self.agent(1, [Rows.reply(self.at - 200)], finished=True)
        self.working(2, parentAgentId=parent)
        proc = self.restart()
        self.assertIn(aid(2), self.said())
        self.end(proc)
        self.at += 20
        self.restart()
        self.assertEqual(self.said(), "")

    def compact(self, at, kept=()):
        self.main(self.old, [{"type": "system", "subtype": "compact_boundary", "uuid": str(uuid.uuid4()), "timestamp": ts(at),
                              "compactMetadata": {"trigger": "auto", **({"preservedMessages": {"allUuids": list(kept)}} if kept else {})}},
                             {"type": "api-request-blob", "content": "toolu_1 toolu_2",   # the engine's copy of what it sent: no row
                               "message": Rows.call(at, "toolu_1", "Agent")["message"]}])

    def launch(self, n, at):
        """The main loop's launch of one, as its rows: the call and the engine's answer."""
        rows = [Rows.call(at, "toolu_%d" % n, "Agent"), Rows.result(at + 1, "toolu_%d" % n, "Async agent launched successfully.")]
        self.main(self.old, rows)
        return [r["uuid"] for r in rows]

    def test_it_names_mine_that_the_engine_does_not_find_in_what_it_loads(self):
        self.launch(1, self.at - 1000)
        self.compact(self.at - 900)
        self.launch(2, self.at - 800)
        kept = self.launch(3, self.at - 700)
        old, older = (self.working(n, toolUseId="toolu_%d" % n) for n in (1, 2))
        kept_one = self.working(3, toolUseId="toolu_3")
        its = self.working(5, parentAgentId=old)
        self.compact(self.at - 600, kept)
        self.launch(4, self.at - 500)
        since, unknown = self.working(4, toolUseId="toolu_4"), self.working(6)
        self.restart()
        text = self.said()
        for agent in (old, older):
            self.assertIn('- %s "job' % agent, text)
        self.assertIn('%s "job 1" (yours)' % old, text)
        self.assertIn("- " + its, text)
        for agent in (kept_one, since, unknown):
            self.assertNotIn("- " + agent, text)

    def test_a_session_another_process_runs_too_says_nothing(self):
        parent = self.agent(1, [Rows.reply(self.at - 200)], finished=True)
        self.working(2, parentAgentId=parent)
        self.assertEqual(self.said(), "", "no process of its own on record")
        self.restart()
        self.live(sid=self.old)
        self.assertEqual(self.said(), "")


class Link(Moved):
    def test_it_links_the_transcript_and_copies_the_details_and_leaves_the_old_folder_alone(self):
        a = self.working(1)
        self.move()
        folder = os.path.dirname(self.file(self.old, a))
        before = {n: os.stat(os.path.join(folder, n)).st_mtime_ns for n in os.listdir(folder)}
        self.assertEqual(self.link(a), (True, ""))
        self.assertEqual(os.path.realpath(self.file(self.new, a)), os.path.realpath(self.file(self.old, a)))
        self.assertTrue(os.path.islink(self.file(self.new, a)))
        self.assertFalse(os.path.islink(self.file(self.new, a, ".meta.json")))
        with open(self.file(self.new, a, ".meta.json")) as f:
            self.assertEqual(json.load(f)["description"], "job 1")
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.file(self.new, a)))),
                         ["agent-%s.jsonl" % a, "agent-%s.meta.json" % a])
        self.assertEqual({n: os.stat(os.path.join(folder, n)).st_mtime_ns for n in os.listdir(folder)}, before)
        self.assertEqual(self.link(a), (True, ""), "there already")

    def test_what_the_engine_put_there_stays(self):
        a = self.working(1)
        self.move()
        mine = self.file(self.new, a, ".meta.json")
        os.makedirs(os.path.dirname(mine))
        with open(mine, "w") as f:
            f.write('{"description":"the engine\'s"}')
        self.assertEqual(self.link(a), (True, ""))
        with open(mine) as f:
            self.assertIn("the engine's", f.read())

    def test_only_an_agent_id_of_the_session_it_was_moved_from(self):
        a = self.working(1)
        other = self.agent(2, [Rows.call(self.at - 9, "t1", "Bash")], sid=str(uuid.uuid4()))
        self.assertEqual(self.link(a), (False, ""), "no move names this session")
        self.move()
        for name in (other, aid(77), a[:-1], a + "\n", "../../%s/subagents/agent-%s" % (self.old, a), "*"):
            self.assertEqual(self.link(name), (False, ""), name)
        self.assertFalse(os.path.exists(os.path.dirname(self.file(self.new, a))))

    def test_one_at_work_in_the_old_session_is_not_linked(self):
        a = self.working(1)
        self.move()
        self.live(sid=self.old, started=(self.at - 5000) * 1000)     # its process is still up, with no conversation since the move
        self.assertEqual(self.link(a)[0], True)
        os.unlink(self.file(self.new, a))
        with open(self.file(self.old, a), "a") as f:   # it wrote on after the move
            f.write(json.dumps({**Rows.result(self.at + 90, "t1"), "sessionId": self.old}) + "\n")
        linked, why = self.link(a)
        self.assertFalse(linked)
        self.assertIn(self.old[:8], why)
        self.assertEqual(self.notice(), "")
        self.assertFalse(os.path.lexists(self.file(self.new, a)))

    def test_one_the_original_opened_again_may_run_before_it_has_a_turn_is_not_linked(self):
        a = self.working(1)
        self.move()
        self.live(sid=self.old, started=(self.at + 10) * 1000)
        self.assertFalse(self.link(a)[0])

    def test_one_the_reopened_original_may_run_is_not_linked_until_it_rests(self):
        a = self.working(1)
        self.move()
        self.main(self.old, [Rows.prompt(self.at + 20, "I went on here"), Rows.reply(self.at + 30)])
        _, proc = self.live(sid=self.old)
        self.assertFalse(self.link(a)[0])
        with open(self.file(self.old, a), "a") as f:
            f.write(json.dumps({**Rows.reply(self.at + 35), "sessionId": self.old}) + "\n")
        self.assertTrue(self.link(a)[0], "its turn is over there")
        os.unlink(self.file(self.new, a))
        with open(self.file(self.old, a), "a") as f:
            f.write(json.dumps({**Rows.prompt(self.at + 36), "sessionId": self.old}) + "\n")
        self.assertFalse(self.link(a)[0])
        self.end(proc)
        self.assertTrue(self.link(a)[0], "nothing runs it")

    def test_one_another_session_moved_from_the_same_one_runs_is_not_linked(self):
        a, twin = self.working(1), str(uuid.uuid4())
        self.move(at=self.at - 30, new=twin)
        self.carry(a, new=twin)
        self.move()
        self.live(sid=twin, kind="bg")
        linked, why = self.link(a)
        self.assertFalse(linked)
        self.assertIn(twin[:8], why)

    def test_nothing_is_linked_while_a_sessions_record_cannot_be_read(self):
        a = self.working(1)
        self.move()
        torn = self.peer_path(os.getpid())
        os.makedirs(os.path.dirname(torn), exist_ok=True)
        with open(torn, "w") as f:
            f.write('{"pid": 1, "sess')
        linked, why = self.link(a)
        self.assertFalse(linked)
        self.assertIn("send the message again", why)
        self.assertIn(a, self.notice(), "it is still told of")
        gone = subprocess.Popen(["true"])
        gone.wait()
        os.rename(torn, self.peer_path(gone.pid))
        self.assertTrue(self.link(a)[0], "a dead process's record is no session's")

    def test_two_sessions_moved_from_one_never_both_keep_a_link(self):
        a, twin = self.agent(1, [Rows.call(self.at - 90, "t1", "Bash"), Rows.prompt(self.at - 1, "[Request interrupted by user]")]), \
            str(uuid.uuid4())
        self.move(at=self.at - 30, new=twin)
        self.move()
        self.live(sid=twin, kind="bg")
        self.live(sid=self.new, kind="bg")
        self.assertTrue(self.link(a, sid=twin)[0])
        self.assertFalse(self.link(a)[0], "the other has just linked it")
        self.assertFalse(os.path.lexists(self.file(self.new, a, ".meta.json")))
        old = time.time() - 3600
        os.utime(self.file(twin, a), (old, old), follow_symlinks=False)
        self.assertTrue(self.link(a)[0], "it rests there")
        os.unlink(self.file(self.new, a))
        os.unlink(self.file(self.new, a, ".meta.json"))
        os.unlink(self.file(twin, a))
        real = os.symlink

        def both(source, here):         # the other links it between this one's look and its link
            real(source, here)
            real(source, self.file(twin, a))
        with mock.patch.object(L.os, "symlink", both), \
                mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.new}):
            linked, why = L.link(self.new, a)
        self.assertFalse(linked)
        self.assertIn(twin[:8], why)
        self.assertEqual(os.listdir(os.path.dirname(self.file(self.new, a))), [])

    def test_a_revived_one_running_elsewhere_is_not_linked(self):
        a, twin = self.working(1, finished=True, revivedAt=ts(self.at - 300)), str(uuid.uuid4())
        self.move(at=self.at - 30, new=twin)
        self.carry(a, new=twin)
        old = time.time() - 3600
        os.utime(self.file(twin, a), (old, old), follow_symlinks=False)
        self.move()
        self.live(sid=twin, kind="bg")
        self.assertFalse(self.link(a)[0])

    def test_after_a_second_move_the_link_names_the_transcript_itself(self):
        a, last = self.working(1), str(uuid.uuid4())
        self.move(at=self.at - 30)
        self.carry(a)
        self.move(old=self.new, new=last)
        self.assertEqual(self.link(a, sid=last), (True, ""))
        self.assertEqual(os.readlink(self.file(last, a)), os.path.realpath(self.file(self.old, a)))


if __name__ == "__main__":
    unittest.main()
