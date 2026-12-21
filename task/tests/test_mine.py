"""The thread's checklist (D1 and D2 of docs/doperpowers/specs/2026-12-21-thread-checklist-design.md): `task mine
<verb> ...` runs `sminos mine <verb> ...`, its arguments, standard input, output and exit passed through, ahead of
everything of the ticket board, in any directory."""
import base64
import signal
import subprocess
import time
import unittest

from harness import SESSION, TASK, BoardCase

MINE_HELP = (TASK.parent.parent / "cli" / "mine_help.txt").read_text()
HUMAN_HELP = (TASK.parent.parent / "cli" / "human_help.txt").read_text()
LINE = ("task mine: your thread's own checklist of long-horizon standing work (task mine --help); not for work a "
        "spec, plan or PR already tracks.\n")

ARGVS = [
    ["add", "Bind C5 gates to admitted recordings"],
    ["add", "one", "two with spaces", "three; $HOME `x` 'q' \"dq\" ünïcode ✓", "--note", "a note, with $signs"],
    ["start", "3", "5"],
    ["done", "3", "--note", "shipped"],
    ["done", "1", "2", "3"],
    ["drop", "4", "--note", "no longer needed: \"quoted\""],
    ["edit", "2", "--subject", "new subject", "--note", ""],
    ["list"],
    ["list", "--all", "--notes"],
    ["list", "@reviewer"],
    ["list", "--notes", "@builder#11111111 (widgets on laptop)"],
    ["add", "--", "--help", "-h"],
    ["frobnicate", "x", "--whatever"],  # sminos validates, not task
    ["add", ""],
]


class MineCase(BoardCase):
    def answer(self, stdout="", stderr="", exit=0, sig=None):
        self.sminos["mine"] = {"stdout": stdout, "stderr": stderr, "exit": exit}
        if sig:
            self.sminos["mine"]["signal"] = sig
        self.save()

    def mine_calls(self):
        return [e for e in self.sminos_calls(whole=True) if e["argv"][:1] == ["mine"]]


class PassThroughTest(MineCase):
    def test_each_verbs_arguments_reach_sminos_mine_unchanged(self):
        for argv in ARGVS:
            with self.subTest(argv=argv):
                self.clear_log()
                code, _, err = self.task("mine", *argv, repo=False)
                self.assertEqual(code, 0, err)
                calls = self.mine_calls()
                self.assertEqual([c["argv"] for c in calls], [["mine"] + argv])
                self.assertEqual(calls[0]["session"], SESSION)
                self.assertEqual(self.calls(), [], "the ticket board was looked at")

    def test_output_and_the_exits_sminos_shares_pass_through(self):
        for exit in (0, 2, 3):
            with self.subTest(exit=exit):
                self.answer(stdout="#3 [in_progress] Bind C5 gates\n", stderr="said on stderr\n", exit=exit)
                code, out, err = self.task("mine", "list", repo=False)
                self.assertEqual((code, out, err), (exit, "#3 [in_progress] Bind C5 gates\n", "said on stderr\n"))

    def test_any_other_exit_is_1(self):
        for exit, sig in ((1, None), (4, None), (5, None), (75, None), (0, signal.SIGTERM)):
            with self.subTest(exit=exit, signal=sig):
                self.answer(stdout="partial\n", stderr="the store is busy\n", exit=exit, sig=sig)
                code, out, err = self.task("mine", "done", "1", repo=False)
                self.assertEqual(code, 1)
                self.assertEqual(out, "partial\n")
                self.assertIn("the store is busy\n", err)

    def test_standard_input_reaches_sminos_byte_for_byte(self):
        body = "line one\r\n\ttabbed ✓ $x\n\n\nno final newline"
        self.task("mine", "add", "x", repo=False, input=body)
        self.assertEqual(base64.b64decode(self.mine_calls()[0]["stdin"]).decode(), body)

    def test_a_call_is_bounded_at_the_clients_timeout(self):
        run = ("import sys; sys.path.insert(0, sys.argv[1]); import mine, sminos_client; sminos_client.TIMEOUT = 1; "
               "sys.exit(mine.run(sys.argv[2:]))")
        self.answer(stdout="late\n")
        self.sminos["mine"]["sleep"] = 3
        self.save()
        done = subprocess.run(["python3", "-B", "-c", run, str(TASK.parent.parent / "cli"), "list"], env=self.env(),
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("gave no answer within 1 s", done.stderr)

    def test_no_sminos_exits_1_saying_sminos_keeps_the_checklist(self):
        for where in ("", str(self.tmp / "no-such-sminos")):
            for argv in (["add", "x"], ["list"], ["done", "1"]):
                with self.subTest(where=where, argv=argv[0]):
                    code, out, err = self.task("mine", *argv, repo=False, env={"TASK_SMINOS": where})
                    self.assertEqual(code, 1)
                    self.assertEqual(out, "")
                    self.assertEqual(len(err.strip().splitlines()), 1, err)
                    self.assertIn("checklist is kept by sminos", err)
                    self.assertIn("not installed", err)


class HelpTest(MineCase):
    def test_help_forms_print_the_help_file_whole_and_run_nothing(self):
        for argv in (["--help"], ["-h"], ["add", "--help"], ["done", "1", "-h"], ["list", "--all", "--help"],
                     ["edit", "--note", "x", "-h"], ["frobnicate", "--help"]):
            with self.subTest(argv=argv):
                self.clear_log()
                code, out, err = self.task("mine", *argv, repo=False, env={"TASK_SMINOS": ""})
                self.assertEqual((code, out, err), (0, MINE_HELP, ""))
                self.assertEqual(self.sminos_calls(), [])

    def test_a_help_flag_after_the_end_of_flags_is_data_for_sminos(self):
        self.answer(stdout="#1 [pending] --help\n")
        code, out, _ = self.task("mine", "add", "--", "--help", repo=False)
        self.assertEqual((code, out), (0, "#1 [pending] --help\n"))
        self.assertEqual([c["argv"] for c in self.mine_calls()], [["mine", "add", "--", "--help"]])

    def test_a_bare_task_mine_prints_the_help_to_stdout_and_exits_2(self):
        self.clear_log()
        code, out, err = self.task("mine", repo=False)
        self.assertEqual((code, out, err), (2, MINE_HELP, ""))
        self.assertEqual(self.sminos_calls(), [])

    def test_the_help_text_is_the_binding_one(self):
        self.assertTrue(MINE_HELP.startswith("task mine: your thread's own checklist of standing long-horizon work. "
                                             "sminos keeps it for the thread, so it survives compaction, a seat fill "
                                             "and a hand-off, and its open items come back after a compaction. Not "
                                             "for single tasks a spec, plan or PR already tracks.\n"))
        self.assertTrue(MINE_HELP.endswith("@thread reads another thread's list, read-only\n"))
        self.assertEqual(len(MINE_HELP.splitlines()), 7)

    def test_task_help_carries_the_mine_line_between_the_two_boards(self):
        for argv in (["--help"], ["-h"]):
            with self.subTest(argv=argv):
                code, out, _ = self.task(*argv, repo=False)
                self.assertEqual(code, 0)
                self.assertTrue(out.startswith(HUMAN_HELP + "\n" + LINE), out[:600])
                self.assertIn("usage: task", out[len(HUMAN_HELP + "\n" + LINE):])
        code, _, err = self.task(repo=False)
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith(HUMAN_HELP + "\n" + LINE), err[:600])

    def test_mine_is_no_ticket_board_verb(self):
        _, out, _ = self.task("--help", repo=False)
        self.assertNotIn("mine,", out)
        self.assertNotIn("{", out)
        # A form the human's board and the ticket board's parser do not know is the parser's.
        code, _, err = self.task("mine-x", repo=False)
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)


class OutsideTheTicketBoardTest(MineCase):
    def test_in_a_directory_that_is_no_repository_and_a_clone_with_no_board(self):
        no_board = self.clone("no-board", defaults={"origin": None})
        for cwd in (self.outside, no_board):
            with self.subTest(cwd=cwd.name):
                self.clear_log()
                code, _, err = self.task("mine", "list", repo=False, cwd=cwd)
                self.assertEqual(code, 0, err)
                self.assertEqual(len(self.mine_calls()), 1)
                self.assertEqual(self.calls(), [], "gh was called")

    def test_it_reads_no_ticket_board_module(self):
        done = subprocess.run(["python3", "-B", "-X", "importtime", str(TASK.parent.parent / "cli" / "main.py"),
                               "mine", "--help"], env=self.env(), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(done.returncode, 0)
        for module in ("claiming", "verbs", "migrate", "github", "argparse"):
            self.assertNotRegex(done.stderr, r"\| +%s\n" % module)

    def test_the_whole_call_is_quick(self):
        self.answer(stdout="")
        best = min(self._timed() for _ in range(5))
        self.assertLess(best, 0.3)

    def _timed(self):
        start = time.monotonic()
        self.task("mine", "list", repo=False)
        return time.monotonic() - start


if __name__ == "__main__":
    unittest.main()
