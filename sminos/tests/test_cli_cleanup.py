#!/usr/bin/env python3
"""End-to-end acceptance tests for Phase 1 Sminos CLI Cleanup (C1–C5).

Covers:
  - C1: retired verbs/flags exit 2 & omitted from help; hidden `send` refuses bare calls;
        frozen `seat spawned: ... [short / uuid]` banner matches MAWS regexes.
  - C2: `spawn` always fresh (never refills stopped/retired seats), optional opaque/brief
        auto-alias (never leaks task text), `--alias`, stdin `-`, `--agent` validation &
        passthrough, and sminos-managed worktree spawn -> retire cleanup vs pre-existing /
        dirty / human-thread-shared preservation.
  - C3: `halt` wake-safety (`wake_refusal` unless `--force`), fresh post-stop `process_holds`
        confirmation, and refusal of remote/interactive/human/channel/multi-target inputs.
  - C4: unified `say --to` (opaque body, literal `@org`/`@log` aliases, multi-recipient,
        cross-project, `EXIT_PARTIAL` = 5, `nothing was sent` only on 0 accepted writes,
        durably queued `seq=None` counted as accepted, `--require-session`), `--broadcast`
        (project / channel / scoped), and `--log` (project / channel bypassing `lead_of`).
"""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "skills", "sminos", "scripts"))
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)

import sminos  # noqa: E402
import sminos_channels as channels  # noqa: E402
import sminos_threads as threads  # noqa: E402
import sminos_worktrees as wt  # noqa: E402
import seat_fixture  # noqa: E402


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com",
         "-c", "init.defaultBranch=main", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


class BaseRig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sminos-cli-cleanup-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.shome = os.path.join(self.tmp, "sminos")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.home, ".claude", "sessions"), exist_ok=True)
        os.makedirs(os.path.join(self.home, ".claude", "projects", "p"), exist_ok=True)
        os.makedirs(self.shome, exist_ok=True)
        os.makedirs(self.repo, exist_ok=True)
        _git(self.repo, "init", "-q")
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("hello\n")
        _git(self.repo, "add", "README.md")
        _git(self.repo, "commit", "-q", "-m", "init")

        self.env_patch = mock.patch.dict(os.environ, {
            "HOME": self.home,
            "SMINOS_HOME": self.shome,
            "DAEMON_HOST": "testhost",
            "DAEMON_BOOT_ID": "boot-1",
            "SMINOS_DERIVE_EVERY": "0",
        })
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        sminos.forget_caches()

        self.orig_cwd = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.orig_cwd)

        # Init local project
        rc, out, err = self.run_cli("project", "init", "--name", "alpha")
        self.assertEqual(rc, 0, out + err)
        self.proj = sminos.resolve_project(self.repo)
        self.assertIsNotNone(self.proj)

    def run_cli(self, *argv, cwd=None, session=None, stdin_data=None):
        out, err = io.StringIO(), io.StringIO()
        prev_cwd = os.getcwd()
        if cwd:
            os.chdir(cwd)
        prev_sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
        prev_stdin = sys.stdin
        try:
            if session is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = session
            if stdin_data is not None:
                class _FakeStdin:
                    def __init__(self, b):
                        self.buffer = io.BytesIO(b)
                    def isatty(self):
                        return False
                sys.stdin = _FakeStdin(stdin_data)
            sminos.forget_caches()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    sminos.main(list(argv))
                    rc = 0
                except SystemExit as e:
                    rc = e.code if isinstance(e.code, int) else 1
        finally:
            sys.stdin = prev_stdin
            if prev_sid is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = prev_sid
            os.chdir(prev_cwd)
            sminos.forget_caches()
        return rc, out.getvalue(), err.getvalue()

    def make_live_peer(self, sid, alias, cwd=None, kind="bg", status="idle"):
        cwd = cwd or self.repo
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(lambda p=proc: (p.kill(), p.wait()))
        rec = {
            "pid": proc.pid, "sessionId": sid, "name": alias, "nameSource": "user",
            "kind": kind, "status": status, "cwd": cwd,
        }
        with open(os.path.join(self.home, ".claude", "sessions", f"{proc.pid}.json"), "w") as f:
            json.dump(rec, f)
        with open(os.path.join(self.home, ".claude", "projects", "p", f"{sid}.jsonl"), "w") as f:
            f.write("{}\n")
        return proc

    def seed_member(self, alias, cwd=None):
        sid = str(uuidlib.uuid4())
        cwd = cwd or self.repo
        self.make_live_peer(sid, alias, cwd=cwd, kind="bg", status="idle")
        seat_fixture.seed_seat(sminos.derive_group(cwd), alias, session=sid, cwd=cwd)
        return sid

    def log_events(self, project=None):
        p = project or self.proj
        return [e for e in sminos.log_read(p) if e["kind"] in ("say", "human")]

    def mock_spawn(self, *argv, cwd=None, session=None, stdin_data=None):
        launched = {}
        def start(args, launch_cwd, settings):
            sid = str(uuidlib.uuid4())
            launched["sid"] = sid
            launched["args"] = list(args)
            launched["cwd"] = launch_cwd
            launched["proc"] = self.make_live_peer(sid, args[args.index("-n") + 1], cwd=launch_cwd, kind="bg")
            return sid[:8], "started"
        def poll(short, max_iter=None):
            return launched["sid"], "working", launched["cwd"]
        with mock.patch.object(sminos, "run_claude_bg", side_effect=start), \
                mock.patch.object(sminos, "poll_uuid", side_effect=poll):
            rc, out, err = self.run_cli("spawn", *argv, cwd=cwd, session=session, stdin_data=stdin_data)
        return rc, out, err, launched


class UntrustedDirectory(BaseRig):
    def test_a_spawn_into_a_directory_claude_does_not_trust_says_what_to_do(self):
        said = sminos.LaunchOutput("Workspace not trusted. Run `claude` in %s once and accept the trust prompt, then "
                                   "retry." % os.getcwd(), status=1)
        with mock.patch.object(sminos, "run_claude_bg", return_value=("", said)):
            rc, out, err = self.run_cli("spawn", "w1", "do the work")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("has not been told to trust", err)
        self.assertNotIn("background id", err)


class RetiredAndHiddenSurface(BaseRig):
    """C1: retired verbs & flags exit 2; hidden send refuses bare calls; help clean."""

    def test_retired_verbs_and_flags_exit_2_and_absent_from_help(self):
        for argv in (
            ("seat", "add", "g", "a"),
            ("fill", "s", "t"),
            ("resume", "s", "m"),
            ("reply", "s"),
            ("wake", "s", "m"),
            ("spawn", "a", "t", "--wait"),
            ("spawn", "a", "t", "--no-wait"),
            ("spawn", "a", "t", "--role", "r"),
            ("spawn", "a", "t", "--vm-project", "o/r"),
            ("spawn", "a", "t", "--vm-confirmed"),
            ("spawn", "a", "t", "--on", "new"),
            ("spawn", "t", "--on", "new"),
            ("send", "alice", "hi"),
        ):
            with self.subTest(argv=argv):
                rc, out, err = self.run_cli(*argv)
                self.assertEqual(rc, 2, out + err)

        rc, out, err = self.run_cli("spawn", "t", "--on", "new")
        self.assertIn("devcloud vm up --enroll", err)
        rc, out, err = self.run_cli("send", "alice", "hi")
        self.assertIn("say --to", err)

        rc, out, err = self.run_cli("help")
        self.assertEqual(rc, 0)
        for absent in ("sminos seat", "sminos fill", "sminos resume", "sminos reply", "sminos wake", "sminos send"):
            self.assertNotIn(absent, out)
        for present in ("sminos spawn", "sminos halt", "sminos say", "sminos find"):
            self.assertIn(present, out)


class SpawnCleanup(BaseRig):
    """C2: fresh-only spawn, opaque/brief auto-alias, --agent, managed worktrees."""

    def test_optional_alias_never_leaks_task_and_brief_derives_slug(self):
        rc, out, err, l1 = self.mock_spawn("supersecret-token-xyzzy do the work")
        self.assertEqual(rc, 0, out + err)
        m = re.match(r"^seat spawned: repo/([^ ]+)  \[[0-9a-z]+ / ([0-9a-f-]{36})\]  status=working$", out.strip())
        self.assertIsNotNone(m, out)
        alias1, sid1 = m.group(1), m.group(2)
        self.assertRegex(alias1, r"^thread-[0-9a-f]{6}$")
        self.assertNotIn("supersecret", alias1)
        self.assertNotIn("xyzzy", alias1)

        rc, out, err, l2 = self.mock_spawn("--brief", "Parser Cleanup!", "other secret task text")
        self.assertEqual(rc, 0, out + err)
        m2 = re.match(r"^seat spawned: repo/([^ ]+)  \[[0-9a-z]+ / ([0-9a-f-]{36})\]  status=working$", out.strip())
        self.assertIsNotNone(m2, out)
        self.assertRegex(m2.group(1), r"^parser-cleanup-[0-9a-f]{4}$")
        self.assertNotIn("secret", m2.group(1))

        # --alias works with 1 positional; 2 positionals + --alias exits 2
        rc, out, err, l3 = self.mock_spawn("--alias", "named-one", "do task")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("seat spawned: repo/named-one", out)
        rc, out, err, _ = self.mock_spawn("pos-name", "do task", "--alias", "flag-name")
        self.assertEqual(rc, 2)

        # stdin `-` with 1 positional
        rc, out, err, l4 = self.mock_spawn("-", stdin_data=b"body from `stdin` $HOME\n")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("body from `stdin` $HOME", l4["args"][-1])

    def test_agent_flag_validated_and_passed_through(self):
        rc, out, err, _ = self.mock_spawn("task", "--agent", "-bad")
        self.assertEqual(rc, 2)
        rc, out, err, _ = self.mock_spawn("task", "--agent", "bad name")
        self.assertEqual(rc, 2)

        rc, out, err, l = self.mock_spawn("helper", "task", "--agent", "doperpowers:plan-executor")
        self.assertEqual(rc, 0, out + err)
        idx = l["args"].index("--agent")
        self.assertEqual(l["args"][idx + 1], "doperpowers:plan-executor")
        seat = sminos.reload_seat(l["sid"])
        self.assertEqual(seat.get("agent"), "doperpowers:plan-executor")
        trec = threads.get(l["sid"])
        self.assertIn("--agent", trec["launch"]["options"])

    def test_spawn_never_refills_live_stopped_or_retired_seat(self):
        rc, out, err, l = self.mock_spawn("worker", "first task")
        self.assertEqual(rc, 0, out + err)
        sid = l["sid"]

        # Colliding while live -> exit 4 with unambiguous address
        rc, out, err, _ = self.mock_spawn("worker", "second task")
        self.assertEqual(rc, 4, out + err)
        self.assertIn("already exists", err)
        self.assertIn(f"sminos say --to @alpha/{sid[:8]}", err)

        # Stop process (transcript exists -> stopped) -> STILL refused exit 4, never refilled!
        l["proc"].kill()
        l["proc"].wait()
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{l['proc'].pid}.json"))
        rc, out, err, _ = self.mock_spawn("worker", "second task")
        self.assertEqual(rc, 4, out + err)
        self.assertIn("already exists (stopped)", err)
        self.assertIn(f"sminos say --to @alpha/{sid[:8]}", err)

        # Retire seat (without purge) -> STILL refused exit 4 pointing to remove!
        rc, out, err = self.run_cli("retire", "worker")
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("sminos fill", out)
        rc, out, err, _ = self.mock_spawn("worker", "third task")
        self.assertEqual(rc, 4, out + err)
        self.assertIn("sminos remove repo/worker", err)

    def test_managed_worktree_spawn_and_retire_cleanup_and_guards(self):
        # 1. Clean managed worktree created by spawn -> removed on retire, branch kept
        rc, out, err, l = self.mock_spawn("wt-clean", "work", "--worktree", "feat-a")
        self.assertEqual(rc, 0, out + err)
        wt_path = os.path.realpath(os.path.join(self.repo, ".claude", "worktrees", "feat-a"))
        self.assertEqual(os.path.realpath(l["cwd"]), wt_path)
        self.assertNotIn("--worktree", l["args"], "sminos owns worktree creation, not claude --worktree")
        seat = sminos.reload_seat(l["sid"])
        self.assertTrue(seat.get("worktree_managed"))
        self.assertEqual(os.path.realpath(seat["cwd"]), wt_path)

        l["proc"].kill()
        l["proc"].wait()
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{l['proc'].pid}.json"))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc, out, err = self.run_cli("retire", "wt-clean")
        self.assertEqual(rc, 0, out + err)
        self.assertFalse(os.path.exists(wt_path), "clean managed worktree removed on retire")
        branches = _git(self.repo, "branch", "--list", "worktree-feat-a")
        self.assertIn("worktree-feat-a", branches, "branch always kept")

        # 2. Pre-existing worktree (worktree_managed=False) is NEVER removed on retire
        pre_path = os.path.join(self.repo, ".claude", "worktrees", "pre-wt")
        os.makedirs(os.path.dirname(pre_path), exist_ok=True)
        _git(self.repo, "worktree", "add", "-b", "worktree-pre-wt", pre_path, "HEAD")
        rc, out, err, l2 = self.mock_spawn("wt-pre", "work", "--worktree", "pre-wt")
        self.assertEqual(rc, 0, out + err)
        self.assertFalse(sminos.reload_seat(l2["sid"]).get("worktree_managed"))
        l2["proc"].kill()
        l2["proc"].wait()
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{l2['proc'].pid}.json"))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc, out, err = self.run_cli("retire", "wt-pre")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(os.path.exists(pre_path), "pre-existing worktree kept on retire")

        # 3. Managed worktree shared by a stopped human-opened thread in $SMINOS_HOME/threads/ is kept!
        rc, out, err, l3 = self.mock_spawn("wt-shared", "work", "--worktree", "shared-wt")
        self.assertEqual(rc, 0, out + err)
        shared_path = os.path.realpath(os.path.join(self.repo, ".claude", "worktrees", "shared-wt"))
        self.assertTrue(sminos.reload_seat(l3["sid"]).get("worktree_managed"))
        human_tid = str(uuidlib.uuid4())
        os.makedirs(threads.store_dir(), exist_ok=True)
        with open(os.path.join(threads.store_dir(), f"{human_tid}.json"), "w") as f:
            json.dump({
                "v": 1, "thread": human_tid, "opened": "human", "current": human_tid,
                "sessions": [human_tid], "launch": {"cwd": shared_path, "options": [], "dropped": []},
                "ended": None, "channels": [], "pending": None,
            }, f)
        l3["proc"].kill()
        l3["proc"].wait()
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{l3['proc'].pid}.json"))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc, out, err = self.run_cli("retire", "wt-shared")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(os.path.exists(shared_path), "worktree shared with stopped human thread kept")
        self.assertIn("is left in place: stopped or active thread", out)

        # 4. Dirty managed worktree (untracked file) is left in place on retire
        rc, out, err, l4 = self.mock_spawn("wt-dirty", "work", "--worktree", "dirty-wt")
        self.assertEqual(rc, 0, out + err)
        dirty_path = os.path.realpath(os.path.join(self.repo, ".claude", "worktrees", "dirty-wt"))
        with open(os.path.join(dirty_path, "uncommitted.txt"), "w") as f:
            f.write("wip\n")
        l4["proc"].kill()
        l4["proc"].wait()
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{l4['proc'].pid}.json"))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc, out, err = self.run_cli("retire", "wt-dirty")
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(os.path.exists(dirty_path), "dirty worktree left in place")
        self.assertIn("is not clean", out)


class HaltCommand(BaseRig):
    """C3: wake-safe reversible `sminos halt` with post-stop confirmation."""

    def test_halt_checks_wake_refusal_force_and_post_stop_confirmation(self):
        rc, out, err, l = self.mock_spawn("sleeper", "do work")
        self.assertEqual(rc, 0, out + err)
        sid = l["sid"]

        # Refuses non-wakeable unless --force
        with mock.patch.object(sminos, "process_holds", return_value=(True, True)), \
                mock.patch.object(sminos, "wake_refusal", return_value="mode"), \
                mock.patch.object(sminos, "stop_background_turn") as stop_fn:
            rc, out, err = self.run_cli("halt", "@sleeper")
        self.assertEqual(rc, 4, out + err)
        self.assertIn("--force", err)
        stop_fn.assert_not_called()

        # --force bypasses wake_refusal and succeeds when post-stop confirms (False, True)
        holds_seq = iter([(True, True), (False, True)])
        with mock.patch.object(sminos, "process_holds", side_effect=lambda _: next(holds_seq)), \
                mock.patch.object(sminos, "wake_refusal", return_value="mode"), \
                mock.patch.object(sminos, "stop_background_turn") as stop_fn:
            rc, out, err = self.run_cli("halt", "@sleeper", "--force")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("halted repo/sleeper", out)
        stop_fn.assert_called_once()

        # Post-stop still held -> exit 1 without claiming halted
        with mock.patch.object(sminos, "process_holds", return_value=(True, True)), \
                mock.patch.object(sminos, "wake_refusal", return_value=""), \
                mock.patch.object(sminos, "stop_background_turn"):
            rc, out, err = self.run_cli("halt", "sleeper")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("still runs", err)
        self.assertNotIn("halted ", out)

        # Post-stop unreadable -> exit 1
        holds_seq2 = iter([(True, True), (False, False)])
        with mock.patch.object(sminos, "process_holds", side_effect=lambda _: next(holds_seq2)), \
                mock.patch.object(sminos, "wake_refusal", return_value=""), \
                mock.patch.object(sminos, "stop_background_turn"):
            rc, out, err = self.run_cli("halt", "sleeper")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("could not be read afterward", err)

        # Already stopped -> exit 0
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc, out, err = self.run_cli("halt", "sleeper")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("stopped already", out)

    def test_halt_refuses_multi_target_human_interactive_and_remote(self):
        rc, out, err = self.run_cli("halt", "@a @b")
        self.assertEqual(rc, 2, out + err)

        # Interactive human-opened session refused
        hsid = str(uuidlib.uuid4())
        self.make_live_peer(hsid, "human-one", kind="interactive")
        sminos.lifecycle(self.proj, hsid, "joined",
                         **sminos.joined_fields("human-one", "user", self.repo, "", "", "", "", "interactive",
                                                session=hsid))
        rc, out, err = self.run_cli("halt", "@human-one")
        self.assertEqual(rc, 4, out + err)
        self.assertIn("background thread spawned by sminos", err)

        # Remote thread routes through peer RPC (refused when unenrolled)
        rsid = str(uuidlib.uuid4())
        sminos.log_append(self.proj, f"far/{rsid}", "joined", session=rsid, alias="far-one",
                          name_source="seat", machine="farbox", cwd="/w", worktree="", role="",
                          seat=rsid, thread=rsid, by="", session_kind="bg")
        rc, out, err = self.run_cli("halt", "@far-one")
        self.assertNotEqual(rc, 0, out + err)
        self.assertIn("not enrolled", err)


class UnifiedSay(BaseRig):
    """C4: `say --to`, `--broadcast`, `--log`, opaque bodies, literal `@org`/`@log`, `seq=None`."""

    def test_to_opaque_body_and_literal_org_log_aliases(self):
        s_alice = self.seed_member("alice")
        s_org = self.seed_member("org")
        s_log = self.seed_member("log")

        # Opaque body starting with `@all` delivered verbatim to alice alone!
        rc, out, err = self.run_cli("say", "--to", "@alice", "@all literal decorator text")
        self.assertEqual(rc, 0, out + err)
        evs = self.log_events()
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[-1]["text"], "@all literal decorator text")
        self.assertEqual([r["session"] for r in evs[-1]["to"]], [s_alice])
        self.assertFalse(evs[-1].get("wake", False))

        # `@org` and `@log` in `--to` resolve as ordinary session aliases, NEVER broadcast/log!
        rc, out, err = self.run_cli("say", "--to", "@org", "direct to org session")
        self.assertEqual(rc, 0, out + err)
        evs = self.log_events()
        self.assertEqual([r["session"] for r in evs[-1]["to"]], [s_org])
        self.assertFalse(evs[-1].get("wake", False))

        rc, out, err = self.run_cli("say", "--to", "@log", "direct to log session")
        self.assertEqual(rc, 0, out + err)
        evs = self.log_events()
        self.assertEqual([r["session"] for r in evs[-1]["to"]], [s_log])
        self.assertFalse(evs[-1].get("wake", False))

        # `@all` and `@project:alpha` rejected exit 2 pointing to --broadcast
        for bad in ("@all", "@project:alpha", "bareword"):
            rc, out, err = self.run_cli("say", "--to", bad, "hi")
            self.assertEqual(rc, 2, out + err)

    def test_to_multi_recipient_partial_zero_writes_and_queued_seq_none(self):
        s_a = self.seed_member("alice")
        s_b = self.seed_member("bob")

        # Both succeed (space-separated and repeatable)
        rc, out, err = self.run_cli("say", "--to", "@alice @bob", "hello both")
        self.assertEqual(rc, 0, out + err)
        evs = self.log_events()
        self.assertEqual({r["session"] for r in evs[-1]["to"]}, {s_a, s_b})

        # Zero writes -> `nothing was sent` as last stdout line, exit 4
        rc, out, err = self.run_cli("say", "--to", "@nonexistent", "hello nobody")
        self.assertEqual(rc, 4, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "nothing was sent")

        # Partial success -> exit 5 (EXIT_PARTIAL) and NEVER prints `nothing was sent`
        rc, out, err = self.run_cli("say", "--to", "@alice", "--to", "@nonexistent", "halfway")
        self.assertEqual(rc, 5, out + err)
        self.assertNotIn("nothing was sent", out)
        self.assertEqual([r["session"] for r in self.log_events()[-1]["to"]], [s_a])

        # Durably queued `seq=None` write + refused peer -> exit 5 and NEVER `nothing was sent`!
        real_append = sminos.log_append
        def queued_append(dest, writer, kind, **fields):
            e = real_append(dest, writer, kind, **fields)
            return {**e, "seq": None}
        with mock.patch.object(sminos, "log_append", side_effect=queued_append):
            rc, out, err = self.run_cli("say", "--to", "@alice @nonexistent", "queued half")
        self.assertEqual(rc, 5, out + err)
        self.assertNotIn("nothing was sent", out)

    def test_broadcast_and_log_opaque_bodies_and_channel_lead_bypass(self):
        s_a = self.seed_member("alice")
        s_b = self.seed_member("bob")

        # --broadcast reaches live sessions with opaque body
        rc, out, err = self.run_cli("say", "--broadcast", "@alice literal broadcast", session=s_a)
        self.assertEqual(rc, 0, out + err)
        ev = self.log_events()[-1]
        self.assertTrue(ev.get("wake"))
        self.assertEqual([r["session"] for r in ev["to"]], [s_b])
        self.assertEqual(ev["text"], "@alice literal broadcast")

        # --log records untagged note with opaque body, waking no one
        rc, out, err = self.run_cli("say", "--log", "@alice literal log note", session=s_a)
        self.assertEqual(rc, 0, out + err)
        ev = self.log_events()[-1]
        self.assertEqual(ev["to"], "*")
        self.assertFalse(ev.get("wake", False))
        self.assertEqual(ev["text"], "@alice literal log note")

        # --log --in <channel> from a terminal MUST NOT route to lead_of(channel)!
        cid = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"
        ch = sminos.make_project(cid, "team-x", "", "")
        os.makedirs(os.path.join(sminos.projects_root(), cid), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), cid, "project.json"), {
            "project": cid, "name": "team-x", "remote": "", "root": "",
            "hub": {"url": "http://127.0.0.1:9", "org": "org-1"},
        })
        os.makedirs(os.path.join(self.shome, "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(self.shome, "daemon", "identity.json"), {
            "org": "org-1", "name": "testhost", "hub": "http://127.0.0.1:9", "former": {},
        })
        alice_member = next(m for m in sminos.members(self.proj) if m.session == s_a)
        with mock.patch.object(channels, "lead_of", return_value=(self.proj, alice_member)) as lead_mock, \
                mock.patch.object(sminos, "streams_here", return_value=False):
            rc, out, err = self.run_cli("say", "--log", "--in", "team-x", "@all terminal note")
        self.assertEqual(rc, 0, out + err)
        lead_mock.assert_not_called()
        ch_evs = [e for e in sminos.log_read(ch) if e["kind"] == "human"]
        self.assertEqual(len(ch_evs), 1)
        self.assertEqual(ch_evs[0]["to"], "*")
        self.assertEqual(ch_evs[0]["text"], "@all terminal note")

        # --require-session fails without CLAUDE_CODE_SESSION_ID and succeeds with one
        rc, out, err = self.run_cli("say", "--require-session", "--log", "needs sid")
        self.assertEqual(rc, 2)
        rc, out, err = self.run_cli("say", "--require-session", "--log", "has sid", session=s_a)
        self.assertEqual(rc, 0, out + err)


    def test_to_cross_project_multi_recipient_opaque_body(self):
        repo_b = os.path.join(self.tmp, "repo-b")
        os.makedirs(repo_b, exist_ok=True)
        _git(repo_b, "init", "-q")
        with open(os.path.join(repo_b, "f.txt"), "w") as f:
            f.write("b\n")
        _git(repo_b, "add", "f.txt")
        _git(repo_b, "commit", "-q", "-m", "init")
        rc, out, err = self.run_cli("project", "init", "--name", "beta", cwd=repo_b)
        self.assertEqual(rc, 0, out + err)
        proj_b = sminos.resolve_project(repo_b)

        s_a = self.seed_member("alice", cwd=self.repo)
        s_b = self.seed_member("bob", cwd=repo_b)
        rc, out, err = self.run_cli("say", "--to", "@alpha/alice @beta/bob", "@all cross-project literal")
        self.assertEqual(rc, 0, out + err)
        evs_a = self.log_events(self.proj)
        evs_b = self.log_events(proj_b)
        self.assertEqual(len(evs_a), 1)
        self.assertEqual(len(evs_b), 1)
        self.assertEqual(evs_a[0]["text"], "@all cross-project literal")
        self.assertEqual(evs_b[0]["text"], "@all cross-project literal")
        self.assertEqual([r["session"] for r in evs_a[0]["to"]], [s_a])
        self.assertEqual([r["session"] for r in evs_b[0]["to"]], [s_b])




class ReviewHardening(BaseRig):
    """End-to-end regressions for review findings across worktrees, spawn, halt, and say --to."""

    def test_retire_keeps_worktree_without_session_id_and_ignores_manual_recheckout(self):
        # 1. Seat with pending_short (current="") must NOT remove its managed worktree
        wt_path, managed = wt.make(self.repo, "pending-wt")
        self.assertTrue(managed)
        tok = wt.read_token(wt_path)
        sid = str(uuidlib.uuid4())
        sminos.meta_set(sid, {
            "uuid": sid, "seat_id": sid, "current": "", "short": "11223344", "pending_short": "11223344",
            "name": "pending-a", "alias": "pending-a", "group": "alpha", "role": "", "brief": "",
            "cwd": wt_path, "worktree": "pending-wt", "worktree_managed": True, "worktree_token": tok,
            "status": "error", "host": sminos.host_name(), "boot_id": sminos.boot_id(), "updated": sminos.now(),
        })
        note = sminos._retire_worktree_note(sminos.reload_seat(sid))
        self.assertIn("no session id was recorded", note)
        self.assertTrue(os.path.isdir(wt_path))

        # 2. Clean managed worktree removed on first retire; manual re-checkout at same path survives second retire
        rc, out, err, l = self.mock_spawn("wt-once", "work", "--worktree", "feat-once")
        self.assertEqual(rc, 0, out + err)
        wt_once = os.path.join(self.repo, ".claude", "worktrees", "feat-once")
        self.assertTrue(os.path.isdir(wt_once))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc1, out1, err1 = self.run_cli("retire", "wt-once")
        self.assertEqual(rc1, 0, out1 + err1)
        self.assertFalse(os.path.exists(wt_once))
        seat_after = sminos.reload_seat(l["sid"])
        self.assertFalse(seat_after.get("worktree_managed"))
        self.assertEqual(seat_after.get("worktree_token"), "")

        # Manually re-check out the preserved branch at the exact same path
        _git(self.repo, "worktree", "add", "-q", wt_once, "worktree-feat-once")
        self.assertTrue(os.path.isdir(wt_once))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc2, out2, err2 = self.run_cli("retire", "wt-once")
        self.assertEqual(rc2, 0, out2 + err2)
        self.assertTrue(os.path.isdir(wt_once), "manual re-checkout must not be deleted by a second retire")

    def test_ordinary_spawn_inside_managed_checkout_takes_worktree_lock(self):
        rc, out, err, _ = self.mock_spawn("wt-owner", "work", "--worktree", "feat-lock")
        self.assertEqual(rc, 0, out + err)
        wt_path = os.path.join(self.repo, ".claude", "worktrees", "feat-lock")
        locked_calls = []
        real_lock = wt.worktree_lock

        def spy_lock(locks_dir, main_root, name):
            locked_calls.append((os.path.realpath(main_root), name))
            return real_lock(locks_dir, main_root, name)

        with mock.patch.object(wt, "worktree_lock", side_effect=spy_lock):
            rc2, out2, err2, _ = self.mock_spawn("child-in-wt", "work inside", "--cwd", wt_path)
        self.assertEqual(rc2, 0, out2 + err2)
        self.assertEqual(locked_calls, [(os.path.realpath(self.repo), "feat-lock")])

    def test_spawn_accepts_intermixed_flags_between_alias_and_task(self):
        rc, out, err, l = self.mock_spawn("worker", "--brief", "my brief", "-", stdin_data=b"stdin body")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("seat spawned: repo/worker", out)
        seat = sminos.reload_seat(l["sid"])
        self.assertEqual(seat["brief"], "my brief")
        self.assertIn("stdin body", seat["task"])

        rc2, out2, err2, _ = self.mock_spawn("worker2", "--cwd", self.repo, "direct task")
        self.assertEqual(rc2, 0, out2 + err2)
        self.assertIn("seat spawned: repo/worker2", out2)

    def test_halt_pins_resolved_session_across_handoff_and_handles_force_starting_grace(self):
        rc, out, err, l = self.mock_spawn("pin-me", "work")
        self.assertEqual(rc, 0, out + err)
        old_sid = l["sid"]
        new_sid = str(uuidlib.uuid4())
        real_reload = sminos.reload_seat
        calls = {"n": 0}

        def handoff_reload(seat_id):
            s = real_reload(seat_id)
            if s and seat_id == old_sid:
                calls["n"] += 1
                if calls["n"] >= 3:   # mutate after initial resolution (under lock)
                    return {**s, "current": new_sid}
            return s

        stopped_sids = []
        with mock.patch.object(sminos, "reload_seat", side_effect=handoff_reload), \
                mock.patch.object(sminos, "process_holds", return_value=(True, True)), \
                mock.patch.object(sminos, "running_now", return_value={"kind": "bg"}), \
                mock.patch.object(sminos, "stop_background_turn", side_effect=lambda sid, *a: stopped_sids.append(sid)):
            rc_h, out_h, err_h = self.run_cli("halt", "@%s" % old_sid[:8], "--force")
        self.assertEqual(rc_h, 4, out_h + err_h)
        self.assertEqual(stopped_sids, [], "must never stop successor session after handoff")

        # starting grace + held=False -> refused even with --force (never claims already stopped)
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)), \
                mock.patch.object(sminos.wake_module(), "starting", return_value={"short": "abc"}):
            rc_s0, out_s0, err_s0 = self.run_cli("halt", "@pin-me", "--force")
        self.assertEqual(rc_s0, 4, out_s0 + err_s0)
        self.assertNotIn("stopped already", out_s0)

        # starting grace + held=True -> refused without --force, allowed WITH --force
        with mock.patch.object(sminos, "process_holds", return_value=(True, True)), \
                mock.patch.object(sminos, "running_now", return_value={"kind": "bg"}), \
                mock.patch.object(sminos.wake_module(), "starting", return_value={"short": "abc"}):
            rc_s1, out_s1, err_s1 = self.run_cli("halt", "@pin-me")
        self.assertEqual(rc_s1, 4, out_s1 + err_s1)
        self.assertIn("--force", err_s1)

        seq = iter([(True, True), (False, True)])
        with mock.patch.object(sminos, "process_holds", side_effect=lambda _sid: next(seq)), \
                mock.patch.object(sminos, "running_now", return_value={"kind": "bg"}), \
                mock.patch.object(sminos.wake_module(), "starting", return_value={"short": "abc"}), \
                mock.patch.object(sminos, "stop_background_turn") as stop_fn:
            rc_s2, out_s2, err_s2 = self.run_cli("halt", "@pin-me", "--force")
        self.assertEqual(rc_s2, 0, out_s2 + err_s2)
        stop_fn.assert_called_once()

    def test_say_to_uncertain_delivery_exit_5_queued_names_and_independent_channel_targets(self):
        s_a = self.seed_member("alice")
        s_b = self.seed_member("bob")

        # 1. One sent, one uncertain (sent?) -> exit 5 (EXIT_PARTIAL), NOT 0!
        def fake_deliver(dest, member, due=True, owing=None):
            evs = sminos.log_read(dest)
            last = evs[-1]
            return {"outcomes": [(last, "sent" if member.session == s_a else "sent?")]}

        with mock.patch.object(sminos, "deliver_next", side_effect=fake_deliver):
            rc, out, err = self.run_cli("say", "--to", "@alice @bob", "check outcome")
        self.assertEqual(rc, sminos.EXIT_PARTIAL, out + err)
        self.assertNotIn("nothing was sent", out)

        # 2. Queued seq=None reports each recipient individually
        def queued_append(dest, writer, kind, **fields):
            return {"writer": writer, "seq": None, "kind": kind, **fields}

        with mock.patch.object(sminos, "log_append", side_effect=queued_append):
            rc_q, out_q, err_q = self.run_cli("say", "--to", "@alice @bob", "queued body")
        self.assertEqual(rc_q, 0, out_q + err_q)
        self.assertIn("alice: queued (alpha)", out_q)
        self.assertIn("bob: queued (alpha)", out_q)

        # 3. Independent channel resolution: @team-c/alice succeeds even when @team-c/missing fails -> exit 5
        cid = "6d3b0f21-8c4e-8a52-9b7d-3e5f7a9b1c2d"
        ch = sminos.make_project(cid, "team-c", "", "")
        os.makedirs(os.path.join(sminos.projects_root(), cid), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), cid, "project.json"), {
            "project": cid, "name": "team-c", "remote": "", "root": "",
            "hub": {"url": "http://127.0.0.1:9", "org": "org-1"},
        })
        os.makedirs(os.path.join(self.shome, "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(self.shome, "daemon", "identity.json"), {
            "org": "org-1", "name": "testhost", "hub": "http://127.0.0.1:9", "former": {},
        })
        alice_m = next(m for m in sminos.members(self.proj) if m.session == s_a)
        entry = {"thread": s_a, "alias": "alice", "session": s_a}

        def fake_resolve(channel, tag, sid):
            if tag["name"] == "alice":
                return ("in", channel, entry, (self.proj, alice_m))
            sminos.die("no member %s in %s" % (tag["raw"], channel.name), sminos.EXIT_UNKNOWN)

        with mock.patch.object(channels, "resolve_to_target", side_effect=fake_resolve), \
                mock.patch.object(channels, "owing_for", return_value=(None, "")), \
                mock.patch.object(sminos, "deliver_say", return_value=[]), \
                mock.patch.object(sminos, "streams_here", return_value=False):
            rc_c, out_c, err_c = self.run_cli("say", "--to", "@team-c/alice @team-c/missing", "channel msg")
        self.assertEqual(rc_c, sminos.EXIT_PARTIAL, out_c + err_c)
        self.assertNotIn("nothing was sent", out_c)
        ch_evs = [e for e in sminos.log_read(ch) if e.get("text") == "channel msg"]
        self.assertEqual(len(ch_evs), 1, "valid channel recipient still received its write")


    def test_retire_purge_removes_worktree_without_resurrecting_seat_file(self):
        rc, out, err, l = self.mock_spawn("wt-purge", "work", "--worktree", "feat-purge")
        self.assertEqual(rc, 0, out + err)
        wt_path = os.path.join(self.repo, ".claude", "worktrees", "feat-purge")
        self.assertTrue(os.path.isdir(wt_path))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
            rc_p, out_p, err_p = self.run_cli("retire", "--purge", "wt-purge")
        self.assertEqual(rc_p, 0, out_p + err_p)
        self.assertIn("purged", out_p)
        self.assertFalse(os.path.exists(wt_path))
        self.assertFalse(os.path.exists(sminos.meta_path(l["sid"])), "purged seat file must never be recreated")
        self.assertIsNone(sminos.reload_seat(l["sid"]))

    def test_retire_keeps_worktree_during_starting_grace_and_unreadable_transcript_dir(self):
        rc, out, err, l = self.mock_spawn("wt-grace", "work", "--worktree", "feat-grace")
        self.assertEqual(rc, 0, out + err)
        wt_path = os.path.join(self.repo, ".claude", "worktrees", "feat-grace")
        seat = sminos.reload_seat(l["sid"])

        # 1. Accepted wake still within starting grace -> keeps checkout even when process_holds is (False, True)
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)), \
                mock.patch.object(sminos.wake_module(), "starting", return_value={"short": "12345678"}), \
                mock.patch.object(sminos, "job_of", return_value=(True, {"state": "working"})):
            note = sminos._retire_worktree_note(seat)
        self.assertIn("starting grace", note)
        self.assertTrue(os.path.isdir(wt_path))

        # 2. Unreadable transcript directory for another live seat -> fails closed and keeps checkout
        other_sid = self.seed_member("other-live")
        projects_dir = os.path.join(sminos.session_config_dir(other_sid), "projects")
        os.makedirs(projects_dir, exist_ok=True)
        os.chmod(projects_dir, 0o000)
        try:
            with mock.patch.object(sminos, "process_holds", return_value=(False, True)):
                note2 = sminos._retire_worktree_note(seat)
        finally:
            os.chmod(projects_dir, 0o700)
        self.assertIn("could not be read", note2)
        self.assertTrue(os.path.isdir(wt_path))

    def test_say_to_remote_readonly_writer_blocker_and_per_recipient_oserror_isolation(self):
        s_a = self.seed_member("alice")
        s_b = self.seed_member("bob")

        # 1. Local sent + remote published read-only refusal -> EXIT_PARTIAL (5)
        r_sid = str(uuidlib.uuid4())
        rw = "other-mac/%s" % r_sid
        sminos.log_append(self.proj, rw, "joined", session=r_sid, alias="rem", name_source="user",
                          machine="other-mac", cwd="/w", worktree="", role="", seat="", by="",
                          session_kind="seat", repo="repo", branch="main", thread=r_sid)
        sminos.log_append(self.proj, rw, "state", session=r_sid, state="stopped",
                          machine="other-mac", wake="held", why="read-only")
        sminos.forget_caches()
        def ok_local(dest, member, due=True, owing=None):
            return {"outcomes": [(sminos.log_read(dest)[-1], "sent")]}

        with mock.patch.object(sminos, "deliver_next", side_effect=ok_local), \
                mock.patch.object(sminos, "nudge_daemon"):
            rc_ro, out_ro, err_ro = self.run_cli("say", "--to", "@alice @rem", "hello both")
        self.assertEqual(rc_ro, sminos.EXIT_PARTIAL, out_ro + err_ro)
        self.assertIn("refuses it there", out_ro)

        # 2. Earlier sent followed by failed: inbox on same writer -> reports blocker & exits 5
        def blocked_deliver(dest, member, due=True, owing=None):
            last = sminos.log_read(dest)[-1]
            earlier_ok = {"writer": last["writer"], "seq": last["seq"] - 2}
            earlier_bad = {"writer": last["writer"], "seq": last["seq"] - 1}
            if member.session == s_a:
                return {"outcomes": [(earlier_ok, "sent"), (earlier_bad, "failed: inbox")]}
            return {"outcomes": [(last, "sent")]}

        with mock.patch.object(sminos, "deliver_next", side_effect=blocked_deliver):
            rc_blk, out_blk, err_blk = self.run_cli("say", "--to", "@alice @bob", "behind blocker")
        self.assertEqual(rc_blk, sminos.EXIT_PARTIAL, out_blk + err_blk)
        self.assertIn("pending behind an earlier undelivered message (failed: inbox)", out_blk)

        # 3. Per-recipient OSError isolation: alice raises OSError, bob STILL delivered, exits 5
        def failing_first(dest, member, due=True, owing=None):
            if member.session == s_a:
                raise OSError("disk hiccup")
            return {"outcomes": [(sminos.log_read(dest)[-1], "sent")]}

        with mock.patch.object(sminos, "deliver_next", side_effect=failing_first):
            rc_iso, out_iso, err_iso = self.run_cli("say", "--to", "@alice @bob", "isolated error")
        self.assertEqual(rc_iso, sminos.EXIT_PARTIAL, out_iso + err_iso)
        self.assertIn("alice: delivery uncertain", out_iso)
        self.assertIn("bob: sent", out_iso)


    def test_round3_purge_grace_multi_config_relocation_and_ordinary_incomplete(self):
        # 1. `retire --purge` during accepted wake starting grace preserves checkout & never recreates seat file
        rc, out, err, l = self.mock_spawn("wt-pg", "work", "--worktree", "feat-pg")
        self.assertEqual(rc, 0, out + err)
        wt_pg = os.path.join(self.repo, ".claude", "worktrees", "feat-pg")
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)), \
                mock.patch.object(sminos.wake_module(), "starting", return_value={"short": "12345678"}), \
                mock.patch.object(sminos, "job_of", return_value=(True, {"state": "working"})):
            rc_p, out_p, err_p = self.run_cli("retire", "--purge", "wt-pg")
        self.assertEqual(rc_p, 0, out_p + err_p)
        self.assertIn("starting grace", out_p)
        self.assertTrue(os.path.isdir(wt_pg), "purge must keep worktree while accepted wake is in starting grace")
        self.assertFalse(os.path.exists(sminos.meta_path(l["sid"])), "purged seat file must not be recreated")

        # 2. Newer transcript copy in another config cannot hide relocation into the checkout
        rc2, out2, err2, l2 = self.mock_spawn("wt-mc", "work", "--worktree", "feat-mc")
        self.assertEqual(rc2, 0, out2 + err2)
        wt_mc = os.path.join(self.repo, ".claude", "worktrees", "feat-mc")
        other_sid = self.seed_member("reloc-peer")
        cfg1_dir = os.path.join(sminos.session_config_dir(other_sid), "projects", "p1")
        cfg2_dir = os.path.join(self.tmp, "other-cfg", "projects", "p2")
        os.makedirs(cfg1_dir, exist_ok=True)
        os.makedirs(cfg2_dir, exist_ok=True)
        t1 = os.path.join(cfg1_dir, other_sid + ".jsonl")
        t2 = os.path.join(cfg2_dir, other_sid + ".jsonl")
        with open(t1, "w") as f:
            f.write(json.dumps({"type": "user", "cwd": self.repo}) + "\n")
            f.write(json.dumps({"type": "relocated", "sessionId": other_sid, "relocatedCwd": wt_mc}) + "\n")
        with open(t2, "w") as f:
            f.write(json.dumps({"type": "user", "cwd": self.tmp}) + "\n")
        os.utime(t1, (1000, 1000))
        os.utime(t2, (2000, 2000))
        with mock.patch.object(sminos, "process_holds", return_value=(False, True)), \
                mock.patch.object(sminos, "_transcripts_listed", return_value={t1: 1000.0, t2: 2000.0}):
            note_mc = sminos._retire_worktree_note(sminos.reload_seat(l2["sid"]))
        self.assertIn("reloc-peer", note_mc)
        self.assertTrue(os.path.isdir(wt_mc), "newer copy in another config must not hide relocation")

        # 3. Ordinary `spawn --cwd <incomplete worktree>` refuses under the worktree lock
        bare_wt = os.path.join(self.repo, ".claude", "worktrees", "inc-ord")
        _git(self.repo, "worktree", "add", "--no-checkout", "-b", "worktree-inc-ord", bare_wt, "HEAD")
        pre = wt._pre_init_path(self.repo, "inc-ord")
        with open(pre, "w") as f:
            f.write("initializing\n")
        try:
            rc_inc, out_inc, err_inc, _ = self.mock_spawn("ord-child", "work", "--cwd", bare_wt)
        finally:
            os.unlink(pre)
            _git(self.repo, "worktree", "remove", "--force", bare_wt)
        self.assertEqual(rc_inc, 2, out_inc + err_inc)
        self.assertIn("incomplete worktree", err_inc)

    def test_round3_split_append_failure_delivers_accepted_and_queued_remote_readonly_exits_5(self):
        s_a = self.seed_member("alice")
        s_b = self.seed_member("bob")

        # 1. Two audience splits: split 1 appends & delivers (`alice: sent`), split 2 fails with OSError (`bob: not recorded`), exit 5
        fake_splits = [
            ("testhost/w1", {}, [{"session": s_a, "alias": "alice"}], "split body"),
            ("testhost/w2", {}, [{"session": s_b, "alias": "bob"}], "split body"),
        ]
        real_append = sminos.log_append

        def fail_second_split(dest, writer, kind, **fields):
            if writer == "testhost/w2":
                raise OSError("disk full on stream 2")
            return real_append(dest, writer, kind, **fields)

        def ok_deliver(dest, member, due=True, owing=None):
            return {"outcomes": [(sminos.log_read(dest)[-1], "sent")]}

        with mock.patch.object(sminos, "streams_for", return_value=fake_splits), \
                mock.patch.object(sminos, "keep_stream"), \
                mock.patch.object(sminos, "log_append", side_effect=fail_second_split), \
                mock.patch.object(sminos, "deliver_next", side_effect=ok_deliver):
            rc_sp, out_sp, err_sp = self.run_cli("say", "--to", "@alice @bob", "split body")
        self.assertEqual(rc_sp, sminos.EXIT_PARTIAL, out_sp + err_sp)
        self.assertIn("alice: sent", out_sp)
        self.assertIn("bob: not recorded", out_sp)
        self.assertNotIn("nothing was sent", out_sp)

        # 2. Queued seq=None write to remote published read-only member reports refusal and exits 5 (not 0)
        r_sid = str(uuidlib.uuid4())
        rw = "other-mac/%s" % r_sid
        sminos.log_append(self.proj, rw, "joined", session=r_sid, alias="remq", name_source="user",
                          machine="other-mac", cwd="/w", worktree="", role="", seat="", by="",
                          session_kind="seat", repo="repo", branch="main", thread=r_sid)
        sminos.log_append(self.proj, rw, "state", session=r_sid, state="stopped",
                          machine="other-mac", wake="held", why="read-only")
        sminos.forget_caches()

        def queued_append(dest, writer, kind, **fields):
            return {"writer": writer, "seq": None, "kind": kind, **fields}

        with mock.patch.object(sminos, "log_append", side_effect=queued_append):
            rc_qr, out_qr, err_qr = self.run_cli("say", "--to", "@remq", "queued to ro")
        self.assertEqual(rc_qr, sminos.EXIT_PARTIAL, out_qr + err_qr)
        self.assertIn("refuses it there", out_qr)
        self.assertNotIn("nothing was sent", out_qr)


if __name__ == "__main__":
    unittest.main()
