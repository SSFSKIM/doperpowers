#!/usr/bin/env python3
"""A moved session's gate (sminos_move_gate, contract X3): what each of its loops is told, the gate's files, the proof, and the
stand-in that follows a command left on the other machine (sminos_move_follow). Hermetic; what the session's module does with
these files is tested in mods/move.test.ts."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "skills", "sminos", "scripts"))
import sminos as S  # noqa: E402
import sminos_move_follow as F  # noqa: E402
import sminos_move_gate as G  # noqa: E402
import sminos_move_process as P  # noqa: E402
import sminos_move_rest as R  # noqa: E402


def loop(i, state="held", parent="main", depth=1, unread=(), **more):
    return {"id": i, "parent": parent, "depth": depth, "state": state, "role": {"held": "work", "waiting": "wait"}.get(state, "idle"),
            "description": i.upper(), "unread": list(unread), "last_row": "row-" + i, "disk_row": "row-" + i, "transcript": None, **more}


MAIN = {**loop("main", "idle", None, 0)}
COMMAND = {"task": "b1", "loop": "d", "description": "the long build", "command": "make all", "output": "/tmp/x/tasks/b1.output",
           "pid": 7, "start": "Mon Jan  1 00:00:00 2001"}


class Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        p = mock.patch.dict(os.environ, {"SMINOS_HOME": os.path.join(self.dir, "s")})
        p.start()
        self.addCleanup(p.stop)
        self.session = str(uuid.uuid4())

    def plan(self, loops, **more):
        rest = {"session": self.session, "loops": [dict(x) for x in loops],
                **{k: more.pop(k) for k in ("commands", "monitors", "workflows", "unread", "caught", "finished") if k in more}}
        return {"rest": rest, "from": "ay", "to": "bee", "reach": ["ssh", "ay"], **more}

    def composed(self, loops, **more):
        gate, orders = G.compose(self.session, "op1", self.plan(loops, **more), "/g")
        return gate, {a["id"]: a for a in gate["agents"]}, orders


class Compose(Home):
    def test_each_agent_at_work_or_waiting_has_a_notice_and_a_place_in_the_tree(self):
        gate, agents, orders = self.composed([MAIN, loop("a", "waiting"), loop("c", parent="a", depth=2), loop("f", "idle")])
        self.assertEqual([(a["id"], a["parent"], a["role"]) for a in gate["agents"]], [("a", None, "wait"), ("c", "a", "work")])
        self.assertIn("go on with it", agents["c"]["text"])
        self.assertIn("Go on waiting", agents["a"]["text"])
        for a in agents.values():
            self.assertIn("the session you are a subagent of was moved from ay to bee", a["text"])
        self.assertIn("this session was moved from ay to bee", gate["main"]["text"])
        self.assertIn("2 subagents of this session", gate["main"]["text"])
        self.assertFalse(gate["main"]["go"])
        self.assertEqual(gate["finished"]["ids"], ["f"])
        self.assertIn("report-c", orders)

    def test_main_goes_on_where_it_was_cut_or_has_something_unread(self):
        self.assertTrue(self.composed([{**MAIN, "state": "held", "role": "work"}])[0]["main"]["go"])
        gate = self.composed([MAIN], unread=[{"loop": "main", "kind": "message", "from": "peer", "text": "hello there"}])[0]
        self.assertTrue(gate["main"]["go"])
        self.assertIn("hello there", gate["main"]["text"])

    def test_an_agent_with_only_unread_words_is_started_again_with_them(self):
        said = {"loop": "f", "kind": "message", "from": "main", "text": "one more thing"}
        _, agents, _ = self.composed([MAIN, loop("f", "idle", unread=[said])], unread=[said])
        self.assertEqual(agents["f"]["role"], "work")
        self.assertIn("one more thing", agents["f"]["text"])

    def test_a_command_is_followed_by_who_waits_for_it(self):
        gate, agents, orders = self.composed([MAIN, loop("d", "waiting")], commands=[COMMAND], changed={"b1": ["ssh", "ay", "ls"]})
        self.assertEqual([(c["task"], c["loop"]) for c in gate["commands"]], [("b1", "d")])
        self.assertIn("sminos_move_follow.py /g/commands/b1.json", gate["commands"][0]["run"])
        self.assertIn("runs on ay", gate["commands"][0]["description"])
        self.assertIn("goes on running on ay", agents["d"]["text"])
        self.assertEqual({k: orders["b1"][k] for k in ("reach", "copy", "changed", "pid", "machine")},
                         {"reach": ["ssh", "ay"], "copy": COMMAND["output"], "changed": ["ssh", "ay", "ls"], "pid": 7, "machine": "ay"})

    def test_a_command_followed_since_an_earlier_move(self):
        stood = {"kind": "command", "task": "b1", "machine": "bee", "output": "/bee/b1.output", "pid": 3, "start": "then"}
        command = {**COMMAND, "output": "/ay/tasks/s1.output", "stands_for": stood}
        loops = [MAIN, loop("d", "waiting")]
        gate, agents, orders = self.composed(loops, commands=[command])
        self.assertEqual({k: orders["b1"][k] for k in ("machine", "reach", "output", "copy", "pid", "start")},
                         {"machine": "bee", "reach": None, "output": "/bee/b1.output", "copy": None, "pid": 3, "start": "then"},
                         "back where it runs, it is followed itself")
        self.assertIn("(b1) goes on running on bee", agents["d"]["text"])
        gate, agents, orders = self.composed(loops, commands=[{**command, "stands_for": {**stood, "machine": "cee", "end": "/e.json"}}])
        self.assertEqual(orders["b1"]["end"], "/e.json")
        self.assertIn("runs on cee", gate["commands"][0]["description"])
        self.assertEqual((orders["b1"]["machine"], orders["b1"]["output"], orders["b1"]["pid"]), ("ay", "/ay/tasks/s1.output", 7), "else by way of what follows it there")

    def test_what_nothing_tells_is_named_to_main(self):
        plan = self.plan([MAIN])
        plan["rest"]["unknown"] = [{"pid": 9, "start": "then", "command": "serve --port 1"}]
        self.assertIn("still runs on ay, and nothing here follows it: pid 9, serve --port 1.", G.compose(self.session, "op1", plan, "/g")[0]["main"]["text"])
        self.assertFalse(G.compose(self.session, "op1", plan, "/g")[0]["main"]["go"])
        # What main waits for may be that one: nothing else would wake it.
        plan["rest"]["lost"] = [{"task": "b9", "loop": "main", "description": "the server", "command": "serve"}]
        main = G.compose(self.session, "op1", plan, "/g")[0]["main"]
        self.assertTrue(main["go"])
        self.assertIn('"the server" (b9) may still run on ay, as one of the processes that nothing here follows (pid 9)', main["text"])

    def test_a_script_that_ended_with_the_process_is_said_to_its_loop(self):
        gate, agents, _ = self.composed([{**MAIN, "scripts": ["C-9"]}, loop("d", scripts=["C-1"])])
        self.assertIn("your script with cell ID C-1 had not ended, and ended with the old process", agents["d"]["text"])
        self.assertNotIn("C-9", agents["d"]["text"])
        self.assertIn("C-9", gate["main"]["text"])
        self.assertFalse(gate["main"]["go"])

    def test_a_command_whose_agent_had_finished_is_mains(self):
        gate, _, _ = self.composed([MAIN], commands=[COMMAND])
        self.assertEqual(gate["commands"][0]["loop"], "main")
        self.assertIn("the long build", gate["main"]["text"])

    def test_a_move_given_up(self):
        gate, agents, orders = self.composed([MAIN, loop("d", "waiting")], commands=[COMMAND], undone=True, files="over ssh")
        self.assertIsNone(orders["b1"]["reach"])
        self.assertIsNone(orders["b1"]["copy"])
        self.assertNotIn("runs on", gate["commands"][0]["description"])
        for text in (gate["main"]["text"], agents["d"]["text"]):
            self.assertIn("was given up", text)
            self.assertNotIn("over ssh", text)

    def test_a_workflow_and_a_monitor_ended_with_the_process(self):
        gate, agents, _ = self.composed([MAIN, loop("d"), loop("w", workflow="wf1")], workflows=[{"run": "wf1", "agents": ["w"]}],
                                        monitors=[{"task": "m1", "loop": "d", "description": "tail", "command": "tail -f x"}])
        self.assertNotIn("w", agents)
        self.assertIn("wf1", gate["main"]["text"])
        self.assertTrue(gate["main"]["go"], "nothing else would wake a main that waited for it")
        self.assertIn("start again now", gate["main"]["text"])
        self.assertIn("tail -f x", agents["d"]["text"])
        gate, _, _ = self.composed([MAIN, loop("d")], monitors=[{"task": "m1", "loop": "d", "description": "tail", "command": ""}])
        self.assertFalse(gate["main"]["go"], "an agent's own monitor is the agent's to start")


class Files(Home):
    def test_written_opened_cleared(self):
        plan = self.plan([MAIN, loop("d", "waiting")], commands=[COMMAND])
        self.assertTrue(G.write(self.session, "op1", plan)["written"])
        d = G.folder(self.session)
        self.assertTrue(G.is_closed(self.session))
        self.assertEqual(sorted(os.listdir(os.path.join(d, "commands"))), ["b1.json", "report-d.json"])
        S.write_json(os.path.join(d, "revival.json"), {"tree": True})
        S.write_json(os.path.join(d, "caught.json"), [{"text": "a word"}])
        G.write(self.session, "op1", plan)
        self.assertFalse(os.path.exists(os.path.join(d, "revival.json")), "while closed it is written anew")
        self.assertTrue(os.path.exists(os.path.join(d, "caught.json")), "what was given behind it stays")
        with self.assertRaisesRegex(G.Refused, "no gate of this move"):
            G.open(self.session, "op2")
        with mock.patch.object(R, "ask", side_effect=R.Refused("no bridge")):
            self.assertEqual(G.open(self.session, "op1"), {"opened": True, "heard": False})
        self.assertFalse(G.is_closed(self.session))
        self.assertFalse(G.write(self.session, "op1", plan)["written"], "never closed again once opened")
        self.assertFalse(G.is_closed(self.session))
        self.assertTrue(G.write(self.session, "op2", plan)["written"], "the next move closes it")
        self.assertFalse(os.path.exists(os.path.join(d, "caught.json")))
        self.assertFalse(G.clear(self.session, "op1")["cleared"])
        self.assertTrue(G.clear(self.session, "op2")["cleared"])
        self.assertFalse(os.path.exists(d))

    def test_a_writing_cut_short_is_taken_up_with_what_was_caught_since(self):
        plan, caught = self.plan([MAIN]), os.path.join(G.folder(self.session), "caught.json")
        G.write(self.session, "op1", plan)
        os.unlink(os.path.join(G.folder(self.session), "closed"))
        S.write_json(caught, [{"text": "of the move before"}])
        with mock.patch.object(G, "compose", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            G.write(self.session, "op2", plan)
        self.assertTrue(G.is_closed(self.session))
        self.assertFalse(os.path.exists(caught))
        S.write_json(caught, [{"text": "of this one"}])
        G.write(self.session, "op2", plan)
        self.assertEqual(S.json_at(caught), [{"text": "of this one"}])
        with mock.patch.object(G.os, "listdir", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            G.write(self.session, "op3", plan)
        self.assertTrue(G.clear(self.session, "op3")["cleared"], "one that was only begun is this move's to clear")

    def test_a_plan_of_another_session(self):
        with self.assertRaisesRegex(G.Refused, "another session's"):
            G.write(str(uuid.uuid4()), "op1", self.plan([MAIN]))

    def test_revival_reads_each_agents_fate(self):
        G.write(self.session, "op1", self.plan([MAIN, loop("a"), loop("b")]))
        S.write_json(os.path.join(G.folder(self.session), "revival.json"),
                     {"pid": 1, "tree": True, "main": "noted", "agents": {"a": {"state": "on"}, "b": {"state": "missing", "why": "no transcript"}}})
        with mock.patch.object(S, "running_now", lambda s: {"pid": 1}):
            got = G.revival(self.session, "op1")
        self.assertEqual((got["open"], got["running"], got["tree"], got["done"], got["missing"]), (False, True, True, False, ["b"]))

    def test_revival_of_a_process_before_says_nothing_of_the_one_that_runs(self):
        G.write(self.session, "op1", self.plan([MAIN, loop("a")]))
        S.write_json(os.path.join(G.folder(self.session), "revival.json"),
                     {"pid": 1, "tree": True, "done": True, "main": "prompted", "agents": {"a": {"state": "on"}}, "commands": {"b1": {"loop": "a", "id": "x"}}})
        for runs, is_running in (({"pid": 2}, True), (None, False)):
            with mock.patch.object(S, "running_now", lambda s, runs=runs: runs):
                got = G.revival(self.session, "op1")
            self.assertEqual((got["running"], got["tree"], got["done"], got["main"], [a["state"] for a in got["agents"]], got["commands"]),
                             (is_running, False, False, "held", ["held"], {}))

    def test_the_move_is_over_for_the_session_once_the_mover_says_so(self):
        G.write(self.session, "op1", self.plan([MAIN]))
        path, settled = (os.path.join(G.folder(self.session), n) for n in ("revival.json", "settled"))
        with mock.patch.object(S, "running_now", lambda s: {"pid": 1}):
            for now, is_over in (({"pid": 1, "tree": True}, False), ({"pid": 2, "tree": True, "done": True}, False), ({"pid": 1, "tree": True, "done": True}, True)):
                S.write_json(path, now)
                G.revival(self.session, "op1")
                self.assertFalse(os.path.exists(settled), "asking settles nothing")
                if not is_over:
                    with self.assertRaisesRegex(G.Refused, "does not say"):
                        G.settle(self.session, "op1")
            with mock.patch.object(S, "write_json", side_effect=OSError("full")), self.assertRaisesRegex(G.Refused, "written down"):
                G.settle(self.session, "op1")
            self.assertEqual([G.settle(self.session, "op1") for _ in range(2)], [{"settled": True}] * 2)
            self.assertTrue(os.path.exists(settled))
            with open(path, "w") as f:
                f.write("{")
            with self.assertRaisesRegex(G.Refused, "cannot be read"):
                G.revival(self.session, "op1")

    def transcript(self, *rows):
        path = os.path.join(self.dir, "p", self.session + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
        return path

    def test_no_agent_is_young_enough_for_the_engine_to_start(self):
        path = self.transcript()
        sub = os.path.join(path[:-6], "subagents")
        os.makedirs(os.path.join(sub, "workflows", "wf1"))
        files = [os.path.join(sub, "agent-a1.jsonl"), os.path.join(sub, "workflows", "wf1", "agent-a2.jsonl"), os.path.join(sub, "agent-a3.jsonl")]
        for f in files:
            open(f, "w").close()
        old = time.time() - 70 * 3600
        os.utime(files[2], (old, old))
        link = os.path.join(sub, "agent-a4.jsonl")
        other = os.path.join(self.dir, "other.jsonl")
        open(other, "w").close()
        os.symlink(other, link)
        with open(other, "w") as f:
            f.write("a row\n")
        self.assertEqual(G.age_transcripts(path), {"aged": 3})
        # The engine starts one it reaches by a link too: what is there now is this session's own copy, as old as the rest.
        self.assertLess(max(os.stat(f).st_mtime for f in [*files, link]), time.time() - G.YOUNG)
        with open(link) as f:
            self.assertEqual((f.read(), os.path.islink(link)), ("a row\n", False))
        self.assertGreater(os.stat(other).st_mtime, time.time() - 60, "another session's transcript is not touched")
        self.assertEqual(G.age_transcripts(path), {"aged": 0})
        os.utime(files[0])
        with mock.patch.object(os, "utime", side_effect=PermissionError("no")), self.assertRaisesRegex(G.Refused, "started by the engine"):
            G.age_transcripts(path)

    def test_proof(self):
        last = {"type": "assistant", "uuid": "row-main", "message": {"model": "claude", "content": []}}
        quiet = {"type": "assistant", "uuid": "s1", "message": {"model": "<synthetic>", "content": []}}
        spoke = {"type": "assistant", "uuid": "s2", "message": {"model": "claude", "content": []}}
        path = self.transcript(last, quiet)
        G.write(self.session, "op1", self.plan([MAIN]))
        who = {"session": self.session, "transcript": path, "gate": {"kind": "gated", "phase": "closed", "op": "op1"}}
        with mock.patch.object(R, "ask", lambda *a, **k: who), mock.patch.object(S, "running_now", lambda s: None):
            self.assertTrue(G.proof(self.session, "op1")["holds"])
            self.transcript(last, quiet, spoke)
            with self.assertRaisesRegex(G.Refused, "not as it was at the stop"):
                G.proof(self.session, "op1")
            self.transcript(last)
            for bad in ({"kind": "live"}, {"kind": "gated", "phase": "open", "op": "op1"}, {"kind": "gated", "phase": "closed", "op": "op2"}):
                who["gate"] = bad
                with self.assertRaisesRegex(G.Refused, "does not hold"):
                    G.proof(self.session, "op1")
            who["session"] = "another"
            with self.assertRaisesRegex(G.Refused, "is session another"):
                G.proof(self.session, "op1")


class Prove(Home):
    """The trial's session, whose launcher, stop and removal are stand-ins."""

    def setUp(self):
        super().setUp()
        self.names = ""
        self.ran, self.is_up, self.launch = [], False, lambda: (_ for _ in ()).throw(subprocess.TimeoutExpired("claude", 60))
        self.stuck, self.job = 0, None
        for obj, name, value in ((G, "_claude", self.claude), (G, "LATE_S", 0.1), (G, "OVER_S", 5), (S, "absent_now", lambda s: not self.is_up),
                                 (S, "running_now", lambda s: {"pid": 1} if self.is_up else None), (S, "config_dir", lambda: self.dir)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def claude(self, args, cwd, config, timeout=60):
        self.ran.append(args[0])
        if args[0] == "--bg":
            self.is_up = True
            self.job = os.path.join(self.dir, "jobs", args[2][:8], "state.json")
            os.makedirs(os.path.dirname(self.job))
            S.write_json(self.job, {"sessionId": self.names or args[2]})
            return self.launch()
        if args[0] == "stop":
            self.stuck -= 1
            self.is_up = self.is_up and self.stuck >= 0
        if args[0] == "rm" and not self.is_up:
            os.unlink(self.job)
        return subprocess.CompletedProcess(args, 0, "", "")

    def gates(self):
        root = os.path.join(S.root(), "gate")
        return [n for n in os.listdir(root) if os.path.exists(os.path.join(root, n, "closed"))] if os.path.isdir(root) else []

    def test_one_whose_launcher_gave_no_word_is_ended_too(self):
        self.stuck = 2
        got = G.prove(self.dir)
        self.assertFalse(got["holds"])
        self.assertGreaterEqual(self.ran.count("stop"), 3)
        self.assertEqual((self.is_up, self.gates()), (False, []))

    def test_one_that_does_not_end_stays_held_until_the_next_check(self):
        self.stuck = 99
        with mock.patch.object(G, "OVER_S", 0):
            self.assertIn("could not be ended", G.prove(self.dir)["why"])
        self.assertEqual(len(self.gates()), 1)
        note = os.path.join(S.root(), "gate", self.gates()[0], "trial.json")
        self.stuck = 0
        S.write_json(note, {**S.json_at(note), "by": {"pid": 1, "start": "another time"}})
        G.prove(self.dir)
        self.assertEqual(self.gates(), [])


    def comes_up(self, *rows):
        """prove()'s answer where the engine starts it, and the session's transcript then goes on with `rows`."""
        def launch():
            session = next(n for n in self.gates())
            path = G._path(session, self.dir, self.dir)
            with open(path, "a") as f:
                f.write("".join(json.dumps({"uuid": "r%d" % i, **r}) + "\n" for i, r in enumerate(rows)))
            return subprocess.CompletedProcess([], 0, "backgrounded · %s" % session[:8], "")
        self.launch, began = launch, time.monotonic()
        got = G.prove(self.dir)
        return got, time.monotonic() - began

    def test_what_cannot_hold_is_not_waited_for(self):
        prompt = {"type": "user", "message": {"role": "user", "content": G.PROMPT}}
        got, took = self.comes_up({"type": "user", "message": {"role": "user", "content": "of another plugin"}}, prompt)
        self.assertIn("plugin or its function hooks are not loaded", got["why"])
        self.assertLess(took, 5)
        with mock.patch.object(G, "PROVE_S", 1):
            self.assertIn("not come up within", self.comes_up()[0]["why"])
        row = {"tempo": "blocked", "detail": "stuck on a startup dialog"}
        with mock.patch.object(S.wake_module(), "row_of", lambda s: row), mock.patch.object(G, "PROVE_S", 2), \
                mock.patch.object(S, "running_now", lambda s: None):
            self.assertIn("not come up within", self.comes_up()[0]["why"], "the engine's clock, and no question")
            row["detail"] = "1 new MCP server needs approval"
            self.assertIn("waits for a person's answer first (1 new MCP server needs approval)", self.comes_up()[0]["why"])

    def test_a_job_that_names_another_session_is_left_alone(self):
        self.names = "another"
        self.is_up = False
        launch = self.launch

        def gone():
            self.is_up = False
            return launch()
        self.launch = gone
        self.assertFalse(G.prove(self.dir)["holds"])
        self.assertEqual((self.ran, self.gates()), (["--bg"], []))


@contextlib.contextmanager
def linux_proc(at, **process):
    """A stand-in of Linux's /proc with one process, for the far half."""
    root = os.path.join(at, "proc")

    def write(pid=process["pid"], state=process["state"], ticks=process["ticks"]):
        for path, text in ((folder.boot, "0f" * 4 + "-0f0f-0f0f-0f0f-" + "0f" * 6), (os.path.join(root, str(pid), "stat"),
                           "%d (a b) c) %s 1 %s %d 0" % (pid, state, " ".join("0" * 17), ticks))):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "w") as f:
                f.write(text)
            os.replace(path + ".new", path)
    folder = types.SimpleNamespace(boot=os.path.join(root, "sys/kernel/random/boot_id"), write=write)
    write()
    with mock.patch.object(F, "FAR", F.FAR.replace('PROC = "/proc"', 'PROC = %r' % root).replace('sys.platform.startswith("linux")', "True").replace("WAIT_S = 10.0", "WAIT_S = 0.2")):
        yield folder


class Follow(Home):
    """The far end is a shell on this machine, reached through a script that can refuse and cut, as a link does."""

    def setUp(self):
        super().setUp()
        self.gate = os.path.join(self.dir, "g")
        for sub in ("commands", "reports"):
            os.makedirs(os.path.join(self.gate, sub))
        self.down = os.path.join(self.dir, "down")
        self.reach = os.path.join(self.dir, "reach.sh")
        with open(self.reach, "w") as f:
            f.write("#!/bin/bash\n[ -e %s ] && exit 255\n/bin/bash -c \"$1\" <&0 & p=$!\n"
                    "while kill -0 $p 2>/dev/null; do [ -e %s ] && kill -9 $p; sleep .05; done\n" % (self.down, self.down))
        self.output = os.path.join(self.dir, "b1.output")
        self.copy = os.path.join(self.dir, "copy", "b1.output")
        for n, v in (("RETRY_S", (0.05, 0.1)), ("QUIET_S", 5)):
            p = mock.patch.object(F, n, v)
            p.start()
            self.addCleanup(p.stop)

    def command(self, shell):
        with open(self.output, "w") as out:
            p = subprocess.Popen(["/bin/bash", "-c", shell], stdout=out)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        # reaped as it ends: the far ps would show a zombie of this test's
        threading.Thread(target=p.wait, daemon=True).start()
        return p, {"kind": "command", "task": "b1", "machine": "ay", "reach": ["/bin/bash", self.reach], "output": self.output, "copy": self.copy,
                   **(P.name(p.pid) or {"pid": p.pid, "start": "1.0"}), "description": "the build", "command": shell, "changed": None}

    def follow(self, order, **more):
        got, said = [], []
        ended, tail = F.follow(order, got.append, said.append, **more)
        return ended, b"".join(got).decode(), tail.decode(), said

    def test_the_whole_log_over_a_link_that_drops(self):
        _, order = self.command("for i in 1 2 3 4 5 6; do echo line$i; sleep .5; done")
        def cut():
            time.sleep(0.8)
            open(self.down, "w").close()
            time.sleep(1.5)
            os.unlink(self.down)
        threading.Thread(target=cut, daemon=True).start()
        ended, log, tail, said = self.follow(order)
        self.assertTrue(ended)
        self.assertEqual(log, "".join("line%d\n" % i for i in range(1, 7)))
        self.assertEqual(tail, log)
        self.assertEqual(len(said), 2)
        self.assertIn("ay cannot be reached since", said[0])
        self.assertIn("answers again", said[1])

    def test_a_machine_that_does_not_answer_is_never_read_as_the_commands_end(self):
        _, order = self.command("sleep 30")
        open(self.down, "w").close()
        now = [0.0]

        def sleep(_):
            now[0] += 3600
        ended, log, _, said = self.follow(order, sleep=sleep, clock=lambda: now[0])
        self.assertFalse(ended)
        self.assertGreater(now[0], F.LOST_S)
        self.assertEqual(len(said), 1)

    def test_a_pid_that_is_another_process_now_is_the_commands_end(self):
        _, order = self.command("echo done; sleep 30")
        time.sleep(0.2)
        for another in ("Mon Jan  1 00:00:00 2001", "0" * 32 + "-5"):
            with self.subTest(another), linux_proc(self.dir, pid=order["pid"], state="S", ticks=9):
                ended, log, _, _ = self.follow({**order, "start": another})
                self.assertEqual((ended, log), (True, "done\n"))

    def test_a_reader_in_another_time_zone_follows_on(self):
        _, order = self.command("echo one; sleep 3; echo two")
        ended, log, _, _ = self.follow({**order, "reach": ["/usr/bin/env", "TZ=Pacific/Kiritimati", *order["reach"]]})
        self.assertEqual((ended, log), (True, "one\ntwo\n"))

    def test_a_process_of_linux_is_told_by_its_boot_and_ticks(self):
        _, order = self.command("echo one")
        order.update(pid=41, start="0f" * 16 + "-500")
        asked = []

        def sleep(_):
            """The first look found no /proc to read: that is no end, and it is asked again."""
            asked.append(1)
            folder.write()
        with linux_proc(self.dir, pid=41, state="S", ticks=500) as folder:
            os.unlink(folder.boot)
            threading.Timer(2.5, lambda: folder.write(state="Z")).start()
            began = time.monotonic()
            ended, log, _, _ = self.follow(order, sleep=sleep)
        self.assertEqual((ended, log, len(asked)), (True, "one\n", 1))
        self.assertGreater(time.monotonic() - began, 2, "it ran on until then")

    def run_order(self, order):
        path = os.path.join(self.gate, "commands", order["task"] + ".json")
        S.write_json(path, order)
        p = subprocess.Popen([sys.executable, F.__file__, path], stdout=subprocess.PIPE, text=True)
        for end in (p.stdout.close, p.wait, p.kill):
            self.addCleanup(end)
        return p

    def test_the_stand_in_waits_for_the_agents_and_leaves_the_end_in_words(self):
        _, order = self.command("echo made; sleep 1")
        p = self.run_order({**order, "changed": ["/bin/echo", "out.txt"]})
        time.sleep(1.5)
        self.assertIsNone(p.poll(), "nothing ends before the session's agents are started again")
        open(os.path.join(self.gate, "live"), "w").close()
        out, _ = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0)
        self.assertIn("made", out)
        end = S.json_at(os.path.join(self.gate, "ends", "b1.json"))
        self.assertEqual((end["task"], end["status"]), ("b1", "completed"))
        self.assertIn('"the build" ended on ay', end["summary"])
        self.assertIn("made", end["result"])
        self.assertIn("out.txt", end["result"])
        with open(self.copy) as f:
            self.assertEqual(f.read(), "made\n")

    def test_the_log_that_came_along_stays_until_the_same_has_come_from_the_other_machine(self):
        _, order = self.command("echo one; echo two; sleep 1; echo three")
        os.makedirs(os.path.dirname(self.copy))
        with open(self.copy, "w") as f:
            f.write("one\ntwo\n")
        open(self.down, "w").close()
        open(os.path.join(self.gate, "live"), "w").close()
        p = self.run_order(order)
        time.sleep(1)
        with open(self.copy) as f:
            self.assertEqual(f.read(), "one\ntwo\n", "the other machine has not answered yet")
        os.unlink(self.down)
        p.communicate(timeout=20)
        with open(self.copy) as f:
            self.assertEqual(f.read(), "one\ntwo\nthree\n")

    def test_a_log_that_came_along_and_says_something_else_stays_as_it_is(self):
        _, order = self.command("echo other; sleep 1; echo more")
        os.makedirs(os.path.dirname(self.copy))
        with open(self.copy, "w") as f:
            f.write("one\ntwo\nthree\nfour\n")
        open(os.path.join(self.gate, "live"), "w").close()
        out, _ = self.run_order(order).communicate(timeout=20)
        self.assertIn("other\nmore\n", out)
        with open(self.copy) as f:
            self.assertEqual(f.read(), "one\ntwo\nthree\nfour\n")

    def test_a_command_whose_output_went_elsewhere(self):
        _, order = self.command("sleep 1")
        open(os.path.join(self.gate, "live"), "w").close()
        out, _ = self.run_order({**order, "output": "", "copy": None}).communicate(timeout=20)
        self.assertIn("It ended on ay", out)
        self.assertIn("a place of its own", S.json_at(os.path.join(self.gate, "ends", "b1.json"))["result"])

    def test_the_end_of_a_command_on_a_third_machine_is_the_one_told_between(self):
        open(os.path.join(self.gate, "live"), "w").close()
        there = os.path.join(self.dir, "there.json")
        S.write_json(there, {"task": "b1", "status": "failed", "summary": "lost sight of it", "result": "Files on cee"})
        p, order = self.command("echo the log")
        p.wait()
        self.run_order({**order, "end": there}).communicate(timeout=30)
        self.assertEqual(S.json_at(os.path.join(self.gate, "ends", "b1.json")), {"task": "b1", "status": "failed", "summary": "lost sight of it", "result": "Files on cee"})

    REPORT = {"kind": "report", "task": "report-c", "op": "op1", "agent": "c", "description": "C"}

    def test_a_wait_for_a_report_ends_with_its_move(self):
        open(os.path.join(self.gate, "live"), "w").close()
        S.write_json(os.path.join(self.gate, "gate.json"), {"op": "op1"})
        p = self.run_order(self.REPORT)
        time.sleep(0.5)
        self.assertIsNone(p.poll())
        S.write_json(os.path.join(self.gate, "gate.json"), {"op": "op2"})
        self.assertEqual((p.communicate(timeout=20), p.returncode)[1], 1)

    def test_a_report_is_waited_for(self):
        open(os.path.join(self.gate, "live"), "w").close()
        S.write_json(os.path.join(self.gate, "gate.json"), {"op": "op1"})
        p = self.run_order(self.REPORT)
        time.sleep(0.5)
        self.assertIsNone(p.poll())
        S.write_json(os.path.join(self.gate, "reports", "c.json"), {"task": "c", "status": "completed", "summary": "C", "result": "C is done"})
        out, _ = p.communicate(timeout=20)
        self.assertIn("C is done", out)
        self.assertEqual(S.json_at(os.path.join(self.gate, "ends", "report-c.json"))["result"], "C is done")


if __name__ == "__main__":
    unittest.main()
