#!/usr/bin/env python3
"""sminos calls the ticket board's plugin at a thread's start, `/clear` and
end (docs/doperpowers/specs/2026-11-24-ticket-board-design.md, M6:
acceptance 16 to 19; D5; Interfaces §9).

- The guide: one `task held` call with the session and its thread, the line
  built from what is held, lapsed and offered, and none for nothing; no
  plugin, one below the floor, one that fails and one slower than the bound
  print no line and hold the start no longer than the bound.
- The `/clear` grant: `--cleared-from` the left session's thread, read from
  the note whichever start hook runs first and for a session left that the
  engine has no name for; none for an old note, a session left that is no
  thread, or a start of another source.
- A retire, a purge and a remove, of a thread its human opened and of a
  spawned one: one `task settle --thread`, made once the end has returned
  (the stand-in asks sminos about the thread, as the plugin does, and finds
  it ended or gone), what it released printed, and after a purge or a
  remove each claim it lists unknown with the release bound to it; a plugin
  that fails or is slow fails no retire.
- The ending pass: one settle a pass, never a second while one runs, not
  waited for; daemon.log says when the counts change and each failure once.

Hermetic: test_threads.Machine's temporary HOME and SMINOS_HOME, and the
suite's stand-in for the plugin (task_standin.py, which SMINOS_TASK names).
Run: python3 -B sminos/tests/test_board.py
"""
import os.path, runpy  # noqa: E401 — devcloud and the task plugin kept out first, from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import signal
import subprocess
import sys
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))

from test_threads import records, sminos, threads  # noqa: E402,F401
from test_threads_ended import Ending  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402

CLEARED_HOOK = os.path.join(os.path.dirname(HERE), "hooks", "smns-cleared.sh")
ENROLLED = {"machine": "testhost", "org": "org-1", "url": ""}
REPO = "owner/name"


def row(n, title="Fix the thing", **more):
    return {"repo": REPO, "number": n, "title": title, "url": "https://github.com/%s/issues/%d" % (REPO, n), **more}


def held(held=(), lapsed=(), offered=()):
    return {"v": 1, "held": list(held), "lapsed": list(lapsed), "offered": list(offered)}


def settled(released=(), unknown=(), owed=0, unreachable=()):
    return {"v": 1, "released": list(released), "closed": [], "lapsed": [], "owed": owed, "unknown": list(unknown),
            "unreachable": list(unreachable)}


class Board(Ending):
    def setUp(self):
        super().setUp()
        self.assertTrue(os.environ["SMINOS_TASK"].endswith("task_standin.py"))
        os.environ.pop("SMINOS_TASK_TIMEOUT", None)
        self.daemon._BOARD = None
        self.daemon._BOARD_AGAIN[0] = False
        self.addCleanup(self.board_gone)

    def board_gone(self):
        proc, self.daemon._BOARD = self.daemon._BOARD, None
        gate = self.cfg().get("gate")
        if gate:
            open(gate, "a").close()
        if proc is not None:
            proc.wait(30)

    def cfg(self):
        try:
            with open(os.path.join(os.environ["HOME"], "task-standin.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def standin(self, **cfg):
        with open(os.path.join(os.environ["HOME"], "task-standin.json"), "w") as f:
            json.dump(cfg, f)

    def calls(self):
        try:
            with open(os.path.join(os.environ["HOME"], "task-standin.calls")) as f:
                return [json.loads(line) for line in f if line.strip()]
        except OSError:
            return []

    def no_plugin(self):
        return mock.patch.dict(os.environ, {"SMINOS_TASK": ""})

    def below_floor(self):
        """A copy of the plugin whose manifest says 0.0.9, the only one found."""
        path = os.path.join(self.home, "old-task", "bin", "task")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            f.write("#!/bin/sh\nexec python3 %s \"$@\"\n" % os.environ["SMINOS_TASK"])
        os.chmod(path, 0o755)
        manifest = os.path.join(self.home, "old-task", ".claude-plugin", "plugin.json")
        os.makedirs(os.path.dirname(manifest))
        with open(manifest, "w") as f:
            json.dump({"name": "task", "version": "0.0.9"}, f)
        return mock.patch.object(threads, "task_places", return_value=[("beside sminos", path)])

    def guide(self, sid, source="startup", env=None):
        """The guide's text for `sid`'s start (guide_text, on an enrolled machine), and how long it took."""
        with mock.patch.dict(os.environ, env or {}), mock.patch.object(sminos, "enrollment", return_value=ENROLLED):
            sminos.forget_caches()
            began = time.monotonic()
            out = sminos.guide_text(sid, self.root, source)
            return out, time.monotonic() - began

    def logged(self, needle):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return [line for line in f if needle in line]
        except OSError:
            return []


# ------------------------------------------------------------ the guide (16)


class Guide(Board):
    def test_a_threads_start_makes_one_held_call_and_prints_the_line_built_from_its_answer(self):
        sid, _ = self.opened()
        tid = threads.stamp(sid)
        self.assertTrue(tid)
        self.standin(held=held(held=[row(12, claim=111, since="2026-11-30T00:00:00Z")],
                               lapsed=[row(5, "An old\none", reason="ended", at="2026-11-30T01:00:00Z")]))
        out, _ = self.guide(sid)
        self.assertEqual([c["argv"] for c in self.calls()], [["held", "--session", sid, "--thread", tid, "--json"]])
        line = [x for x in out.splitlines() if x.startswith("Ticket board:")]
        self.assertEqual(line, ['Ticket board: your thread holds owner/name#12 "Fix the thing"; your claim on '
                                'owner/name#5 "An old one" has lapsed (released when your thread ended).'])
        self.assertEqual(self.calls()[0]["task_sminos"], os.path.join(threads.SCRIPT_DIR, "sminos"),
                         "the plugin asks the sminos that called it")

    def test_a_repository_that_is_no_owner_name_is_left_out_of_the_line(self):
        sid, _ = self.opened()
        self.standin(held=held(offered=[row(7, claim=1), dict(row(8, claim=2), repo="o/n; rm -rf ~")]))
        out, _ = self.guide(sid)
        self.assertIn("owner/name#7", out)
        self.assertNotIn("rm -rf", out)

    def test_a_stopped_caller_takes_the_plugin_down_with_it(self):
        self.standin(sleep=60)
        child = subprocess.Popen([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                                  "import sminos_threads as t; t.ask_task(['held', '--session', 'x', '--json'], 50)",
                                  threads.SCRIPT_DIR])
        self.assertTrue(wait_for(lambda: self.calls()))
        child.send_signal(signal.SIGTERM)
        child.wait(30)
        pid = self.calls()[0]["pid"]
        self.assertTrue(wait_for(lambda: not os.path.exists("/proc/%d" % pid) and not self.alive(pid)),
                        "the plugin's process was killed with its caller")

    def alive(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        done = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
        return bool(done.stdout.strip()) and not done.stdout.strip().startswith("Z")

    def test_a_session_with_no_record_yet_passes_its_session_alone(self):
        sid, _ = self.opened()
        with mock.patch.object(threads, "thread_of", return_value=None):
            self.guide(sid)
        self.assertEqual([c["argv"] for c in self.calls()], [["held", "--session", sid, "--json"]])

    def test_nothing_held_lapsed_or_offered_prints_no_line(self):
        sid, _ = self.opened()
        out, _ = self.guide(sid)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("sminos: you are", out)
        self.assertNotIn("Ticket board", out)

    def test_no_answer_prints_no_line_and_holds_the_start_no_longer_than_the_bound(self):
        cases = {"no plugin": lambda: self.no_plugin(), "below the floor": lambda: self.below_floor(),
                 "a non-zero exit": lambda: (self.standin(exit=1, held=held(held=[row(1)])), mock.patch.dict({}))[1],
                 "not its answer": lambda: (self.standin(stdout="[1]"), mock.patch.dict({}))[1],
                 "slower than the bound": lambda: (self.standin(sleep=20, held=held(held=[row(1)])),
                                                   mock.patch.dict({}))[1]}
        for why, make in cases.items():
            with self.subTest(why=why):
                self.fresh()
                sid, _ = self.opened()
                with make():
                    out, took = self.guide(sid)
                self.assertIn("sminos: you are", out)
                self.assertNotIn("Ticket board", out)
                self.assertLess(took, threads.TASK_GUIDE_TIMEOUT + 1.5, "the bound holds the start")
                if why in ("no plugin", "below the floor"):
                    self.assertEqual(self.calls(), [], "nothing is run")


# ------------------------------------------------------------ the /clear grant (17)


class ClearGrant(Board):
    """test_threads_stopped.Clear's scene: a session its human opened
    `/clear`s, the engine's SessionEnd keeps the note, and the new session's
    two start hooks run in the same process, in either order."""
    NEW = "11111111-2222-4333-8444-555555555555"

    def setUp(self):
        super().setUp()
        self.scene()

    def scene(self):
        self.old, self.proc = self.opened(started=int((time.time() - 30) * 1000))
        self.tid = threads.stamp(self.old)
        self.standin(held=held(offered=[row(7, claim=333, since="2026-11-30T00:00:00Z")]))

    def note(self, session=None):
        done = subprocess.run([CLEARED_HOOK], input=json.dumps({"session_id": session or self.old, "reason": "clear",
                                                                "hook_event_name": "SessionEnd"}),
                              text=True, capture_output=True, env={**os.environ, "CLAUDE_PID": str(self.proc.pid)})
        self.assertEqual(done.returncode, 0, done.stderr)

    def env(self):
        return {"CLAUDE_PID": str(self.proc.pid), "CLAUDE_CODE_SESSION_ID": self.NEW}

    def start(self, source="clear", guide_first=True):
        self.peer_set(self.proc, sessionId=self.NEW)
        out = ""
        if guide_first:
            out, _ = self.guide(self.NEW, source, self.env())
        self.hook(self.NEW, source=source, env=self.env())
        if not guide_first:
            out, _ = self.guide(self.NEW, source, self.env())
        return out

    def held_calls(self):
        return [c["argv"] for c in self.calls() if c["argv"][:1] == ["held"]]

    def assert_granted(self, out):
        argv = self.held_calls()
        self.assertEqual(len(argv), 1)
        self.assertEqual(argv[0][argv[0].index("--cleared-from") + 1], self.tid)
        self.assertEqual(argv[0][:3], ["held", "--session", self.NEW])
        self.assertIn('the conversation you cleared from holds owner/name#7 "Fix the thing" (`task takeover 7 --repo '
                      'owner/name` takes it over)', out)

    def test_the_held_call_carries_the_left_thread_whichever_hook_runs_first(self):
        for guide_first in (True, False):
            with self.subTest(guide_first=guide_first):
                if not guide_first:
                    self.fresh()
                    self.scene()
                self.note()
                out = self.start(guide_first=guide_first)
                self.assert_granted(out)
                if not guide_first:
                    with mock.patch.dict(os.environ, self.env()):
                        self.assertEqual(sminos.cleared_witness(self.NEW, "clear")[0], "",
                                         "the name already handed over: the witness no longer answers")

    def test_a_session_left_that_has_no_name_is_granted_too(self):
        self.peer_set(self.proc, name="")
        self.note()
        with mock.patch.dict(os.environ, self.env()):
            self.peer_set(self.proc, sessionId=self.NEW)
            self.assertEqual(sminos.cleared_witness(self.NEW, "clear")[0], "", "no witness for an unnamed session")
        self.assert_granted(self.start())

    def test_no_grant_without_a_believable_note_a_thread_left_or_a_clear(self):
        cases = {
            "an old note": lambda: (self.note(), os.utime(sminos.cleared_note_path(self.proc.pid),
                                                          (time.time() - 61, time.time() - 61))),
            "a session left that is no thread": lambda: self.note(session=str(uuidlib.uuid4())),
            "a thread left that has ended": lambda: (self.note(), self.cli("retire", self.old[:8])),
        }
        for why, make in cases.items():
            with self.subTest(why=why):
                self.fresh()
                self.scene()
                make()
                self.start()
                self.assertEqual(len(self.held_calls()), 1)
                self.assertNotIn("--cleared-from", self.held_calls()[0])
        with self.subTest(why="a start whose source is not clear"):
            self.fresh()
            self.scene()
            self.note()
            self.start(source="resume")
            self.assertNotIn("--cleared-from", self.held_calls()[0])


# ------------------------------------------------------------ retire, purge, remove (18)


class Retire(Board):
    def settle_calls(self):
        return [c for c in self.calls() if c["argv"][:1] == ["settle"]]

    def human(self):
        sid, proc = self.opened()
        return sid, threads.stamp(sid), sid[:8]

    def spawned(self, alias="w1"):
        sid, _ = self.session()
        code, out = self.cli("seat", "add", "g", alias, "--session", sid)
        self.assertEqual(code, 0, out)
        seat = next(s for s in sminos.seats() if s["alias"] == alias)
        return sid, seat["seat_id"], "g/" + alias

    def assert_one_settle_after_the_end(self, tid, gone):
        calls = self.settle_calls()
        self.assertEqual([c["argv"] for c in calls], [["settle", "--thread", tid, "--json"]],
                         "once, naming the thread and stating nothing of its end")
        probe = calls[0]["probe"]
        if gone:
            self.assertEqual(probe["code"], 4, "its record gone: sminos answers for it as for one it never had")
        else:
            self.assertEqual(probe["code"], 0, probe["out"])
            answer = json.loads(probe["out"])
            self.assertEqual((answer["thread"], answer["ended"], answer["local"]), (tid, True, True),
                             "the end had returned, and no lock of it was held, when the plugin asked")

    def test_a_retire_settles_its_thread_once_and_prints_what_was_released(self):
        for kind in ("human", "spawned"):
            with self.subTest(kind=kind):
                self.fresh()
                sid, tid, name = getattr(self, kind)()
                self.standin(probe=True, settle=settled(released=[row(12, claim=111, reason="ended")]))
                code, out = self.cli("retire", name)
                self.assertEqual(code, 0, out)
                self.assert_one_settle_after_the_end(tid, gone=False)
                self.assertIn('ticket board: released owner/name#12 "Fix the thing" (claim 111)', out)

    def test_a_purge_or_a_remove_prints_each_claim_that_stays_with_a_release_bound_to_it(self):
        for kind, verb in (("human", "purge"), ("spawned", "purge"), ("human", "remove"), ("spawned", "remove")):
            with self.subTest(kind=kind, verb=verb):
                self.fresh()
                sid, tid, name = getattr(self, kind)()
                self.standin(probe=True, settle=settled(unknown=[
                    row(7, claim=222, thread=tid, said="exit 4"), row(8, claim=223, thread="another", said="exit 4")]))
                argv = ("retire", name, "--purge") if verb == "purge" else ("remove", name)
                code, out = self.cli(*argv)
                self.assertEqual(code, 0, out)
                self.assert_one_settle_after_the_end(tid, gone=True)
                done = "purged" if verb == "purge" else "removed"
                self.assertIn("release it with: task release 7 --repo owner/name --of 222 --force 'its thread %s was "
                              "%s'" % (tid[:8], done), out)
                self.assertNotIn("#8", out, "another thread's row")

    def test_a_plain_retire_leaves_an_unknown_claim_to_the_next_settle(self):
        sid, tid, name = self.human()
        self.standin(settle=settled(unknown=[row(7, claim=222, thread=tid, said="timeout")]))
        code, out = self.cli("retire", name)
        self.assertEqual(code, 0, out)
        self.assertIn('owner/name#7 "Fix the thing" stays held (sminos said timeout); the next settle', out)
        self.assertNotIn("task release", out)

    def test_a_purge_with_no_answer_says_no_settle_will_release_its_claims(self):
        sid, tid, name = self.human()
        self.standin(exit=1)
        code, out = self.cli("retire", name, "--purge")
        self.assertEqual(code, 0, out)
        self.assertIn("record is gone, so no settle releases its claims: `task settle --thread %s`" % tid, out)

    def test_a_remove_that_cannot_reach_a_board_or_name_a_claim_says_how_to_release_by_hand(self):
        sid, tid, name = self.spawned()
        self.standin(settle=settled(unknown=[row(7, thread=tid, said="exit 4")],
                                    unreachable=[{"repo": REPO, "said": "gh failed"}]))
        code, out = self.cli("remove", name)
        self.assertEqual(code, 0, out)
        self.assertIn('owner/name#7 "Fix the thing" stays held; thread %s' % tid[:8], out)
        self.assertIn("could not be reached (gh failed); once it can be, thread %s's record is gone" % tid[:8], out)
        self.assertNotIn("asks again", out)

    def test_a_plugin_that_fails_or_is_slow_fails_no_retire(self):
        for why, cfg, env in (("fails", {"exit": 1, "stderr": "broken"}, {}),
                              ("answers another shape", {"settle": {"v": 1, "unreachable": 1}}, {}),
                              ("slow", {"sleep": 30}, {"SMINOS_TASK_TIMEOUT": "1"})):
            with self.subTest(why=why):
                self.fresh()
                sid, tid, name = self.human()
                self.standin(**cfg)
                began = time.monotonic()
                with mock.patch.dict(os.environ, env):
                    code, out = self.cli("retire", name)
                self.assertEqual(code, 0, out)
                self.assertLess(time.monotonic() - began, 15)
                self.assertIn("ticket board: no answer (", out)
                self.assertTrue(threads.record_ended(threads.get(tid)), "the retire stands")

    def test_no_plugin_says_nothing(self):
        sid, tid, name = self.human()
        with self.no_plugin():
            code, out = self.cli("retire", name)
        self.assertEqual(code, 0, out)
        self.assertNotIn("ticket board", out)


# ------------------------------------------------------------ the ending pass (19)


class Pass(Board):
    def a_pass(self):
        self.spacing_due()
        sminos.forget_caches()
        began = time.monotonic()
        self.daemon.sweep_threads()
        sminos.forget_caches()
        return time.monotonic() - began

    def test_each_pass_starts_one_settle_never_a_second_while_one_runs_and_does_not_wait(self):
        gate = os.path.join(self.home, "gate")
        self.standin(gate=gate)
        self.assertLess(self.a_pass(), 5, "the tick does not wait for the settle")
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        self.assertEqual(self.calls()[0]["argv"], ["settle", "--json"])
        first = self.daemon._BOARD
        self.a_pass()
        self.assertIs(self.daemon._BOARD, first, "this process's own still runs: none started")
        self.daemon._BOARD = None   # as another process's tick sees it: the lock is held
        self.a_pass()
        self.assertIsNone(self.daemon._BOARD)
        open(gate, "a").close()
        first.wait(30)
        self.assertEqual(len(self.calls()), 1)
        self.a_pass()
        self.daemon._BOARD.wait(30)
        self.assertEqual(len(self.calls()), 2, "the next pass, once it is done")

    def test_a_pass_that_finds_one_in_flight_owes_one_more_started_once_it_is_done(self):
        gate = os.path.join(self.home, "gate")
        self.standin(gate=gate)
        self.a_pass()
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        first = self.daemon._BOARD
        self.a_pass()
        self.assertIs(self.daemon._BOARD, first)
        sminos.forget_caches()
        self.daemon.sweep_threads()   # a tick that is no ending pass, while it runs: nothing yet
        self.assertIs(self.daemon._BOARD, first)
        open(gate, "a").close()
        first.wait(30)
        sminos.forget_caches()
        self.daemon.sweep_threads()   # the next tick: the owed one
        self.assertIsNot(self.daemon._BOARD, first)
        self.daemon._BOARD.wait(30)
        self.assertEqual(len(self.calls()), 2)
        sminos.forget_caches()
        self.daemon.sweep_threads()
        self.assertEqual(len(self.calls()), 2, "owed once")

    def test_a_settle_that_ended_is_reaped_at_the_next_tick_not_the_next_ending_pass(self):
        # Held until the next ending pass, an hour on, its zombie outlived any restart in place in between.
        self.a_pass()
        child = self.daemon._BOARD
        self.assertIsNotNone(child)
        self.assertTrue(wait_for(lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(child.pid)],
                                                        capture_output=True, text=True).stdout.strip()[:1] == "Z", 30),
                        "the settle ended, not reaped yet")
        sminos.forget_caches()
        self.daemon.sweep_threads()   # a tick that is no ending pass
        self.assertIsNone(self.daemon._BOARD)
        with self.assertRaises(ProcessLookupError):
            os.kill(child.pid, 0)
        self.assertEqual(len(self.calls()), 1, "and none started")

    def test_two_children_started_together_leave_one_to_run(self):
        gate = os.path.join(self.home, "gate")
        self.standin(gate=gate)
        cli = os.path.join(threads.SCRIPT_DIR, "sminos.py")
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"), exist_ok=True)
        first = subprocess.Popen([os.sys.executable, "-B", cli, "daemon", "board"])
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        second = subprocess.run([os.sys.executable, "-B", cli, "daemon", "board"], timeout=30)
        self.assertEqual(second.returncode, 0)
        open(gate, "a").close()
        first.wait(30)
        self.assertEqual(len(self.calls()), 1)

    def test_a_child_whose_home_was_removed_creates_nothing(self):
        cli = os.path.join(threads.SCRIPT_DIR, "sminos.py")
        gone = os.path.join(self.home, "gone")
        done = subprocess.run([sys.executable, "-B", cli, "daemon", "board"], timeout=30,
                              env={**os.environ, "SMINOS_HOME": gone})
        self.assertEqual(done.returncode, 0)
        self.assertFalse(os.path.exists(gone))
        self.assertEqual(self.calls(), [])

    def test_no_plugin_starts_nothing(self):
        with self.no_plugin():
            self.a_pass()
        self.assertIsNone(self.daemon._BOARD)

    def test_the_log_says_when_the_counts_change_and_each_failure_once(self):
        unknown = [row(7, claim=222, thread="t-1", said="exit 4")]
        self.standin(settle=settled(unknown=unknown, owed=1, released=[row(12, claim=111, reason="ended")]))
        self.daemon.board_settle()
        self.assertEqual(len(self.logged("1 release owed, 1 claim of threads")), 1)
        self.assertEqual(len(self.logged("released owner/name#12 (ended)")), 1)
        self.standin(settle=settled(unknown=unknown, owed=1))
        self.daemon.board_settle()
        self.assertEqual(len(self.logged("release owed")) + len(self.logged("releases owed")), 1, "no change: no line")
        self.standin(settle=settled(unknown=unknown))
        self.daemon.board_settle()
        self.assertEqual(len(self.logged("0 releases owed, 1 claim of threads")), 1)
        self.standin(exit=1, stderr="gh: not logged in")
        self.daemon.board_settle()
        self.daemon.board_settle()
        self.assertEqual(len(self.logged("gave no answer: task settle exited 1: gh: not logged in")), 1, "once")
        self.standin(settle=settled(unreachable=[{"repo": REPO, "said": "gh failed"}]))
        self.daemon.board_settle()
        self.daemon.board_settle()
        self.assertEqual(len(self.logged("could not reach owner/name: gh failed")), 1, "once")


if __name__ == "__main__":
    unittest.main()
