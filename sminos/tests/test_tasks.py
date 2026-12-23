#!/usr/bin/env python3
"""The Task Board's store, its commands, the door and the start line (the execution document
docs/doperpowers/plans/2026-11-27-task-board-b1.md, M1's Proves; §1 to §3 and §5).

- The store: two processes' assigns, a kill before the replace, a line applied once whatever the target became,
  a writer of a newer version, the door refusing a session, the 501st open task, the history's order, the
  readers writing nothing and only the human's text `show` sending a `seen`, `waiting` unbounded by state or age,
  the human's verbs and their keys.
- The start line: nothing, open tasks, outcomes, more than twenty, a fork; 25 waiting with another deliverer
  marking first; a key whose target moved.
- The target and the asker's rights: a thread running, stopped, held, ended, purged; a /clear's successor in each
  of its states, handed off, cleared twice and forty times, a loop, the left session opened again; a session with
  no thread; MAWS's lane; records that cannot be read.
- A real /clear: the pair written before the alias is released, once whichever hook runs first, and by `remind`
  alone when the record hook was cut short.
- What the tasks' mod reads (M4, `status`): the target's open tasks counted, the session's own open blocking ones
  newest first and at most fifty, the board's address by the sheet's rule for a registration; no write, no
  migration.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine); sessions are `sleep`
processes with engine records the test writes, thread records written as sminos_threads keeps them.
Run: python3 -B sminos/tests/test_tasks.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import fcntl
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import SCRIPTS, Killed, ms_ago, sminos, threads  # noqa: E402
from test_threads_stopped import Rig  # noqa: E402

tasks = sminos.sibling_module("sminos_tasks")
CLI = os.path.join(SCRIPTS, "sminos")
TITLE, BODY = "Log in to the console", "The body, which no start line carries."
DAY = 86400


def sid():
    return str(uuidlib.uuid4())


class Stdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


class Board(Rig):
    """A machine with the Task Board's verbs run in this process, and a world written by hand: thread records,
    the engine's records (live `sleep`s), session records, and a /clear's pairs in the store."""

    def t(self, *argv, session=None, stdin=None, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), mock.patch.object(sys, "stdin", Stdin((stdin or "").encode())), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if "CLAUDE_CODE_SESSION_ID" not in (env or {}):
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            if session:
                os.environ["CLAUDE_CODE_SESSION_ID"] = session
            sminos.forget_caches()
            try:
                sminos.main(["task"] + list(argv))
                code = 0
            except SystemExit as e:
                code = e.code or 0
            finally:
                sminos.forget_caches()
        return code, out.getvalue(), err.getvalue()

    def ok(self, *argv, **kw):
        code, out, err = self.t(*argv, **kw)
        self.assertEqual(code, 0, err)
        return out

    def assign(self, session, cls="blocking", title=TITLE, **kw):
        return self.ok("assign", "--class", cls, "--title", title, session=session, **kw).split()[0]

    def done(self, tid, *more):
        return json.loads(self.ok("done", tid, *more).strip())

    def path(self):
        return tasks.state_path()

    def state(self):
        with open(self.path()) as f:
            return json.load(f)

    def raw(self):
        with open(self.path(), "rb") as f:
            return f.read()

    def write_state(self, s):
        os.makedirs(tasks.tasks_dir(), exist_ok=True)
        tasks._replace(s)

    def thread(self, current, sessions=None, ended=False, stopped=False, tid=None):
        tid = tid or str(uuidlib.uuid4())
        rec = {"thread": tid, "opened": "human", "current": current, "sessions": sessions or [current], "alias": "",
               "launch": {"cwd": self.root}, "channels": [], "created": sminos.now(), "updated": sminos.now()}
        if stopped:
            rec["stopped"] = sminos.now()
        if ended:
            rec["ended"] = {"at": sminos.now(), "reason": "retire", "by": "", "pid": None}
        os.makedirs(threads.store_dir(), exist_ok=True)
        sminos.write_json(os.path.join(threads.store_dir(), tid + ".json"), rec)
        sminos.forget_caches()
        return tid

    def unthread(self, tid):
        os.unlink(os.path.join(threads.store_dir(), tid + ".json"))
        sminos.forget_caches()

    def lane_b(self, session):
        d = os.path.join(sminos.root(), "session-records")
        os.makedirs(d, exist_ok=True)
        sminos.write_json(os.path.join(d, session + ".json"),
                          {"owners": ["@machine"], "origin": {"kind": "maws"}, "source": "hook", "basis": "hook"})

    def pair(self, left, begun, thread=None, at=None):
        s = self.state()
        s["successors"][left] = {"session": begun, "thread": thread, "at": at or tasks.stamp(time.time() - 5)}
        self.write_state(s)

    def target(self, tid="t1"):
        sminos.forget_caches()
        tasks._fresh_engine()
        s = self.state()
        return tasks.target_of(s, s["tasks"][tid])

    def asker(self, session, tid="t1"):
        sminos.forget_caches()
        tasks._fresh_engine()
        s = self.state()
        return tasks.is_asker(s, s["tasks"][tid], session)

    def line(self, **f):
        return json.dumps({"v": 1, "key": str(uuidlib.uuid4()), **f})


# ------------------------------------------------------------ the store


class Store(Board):
    def test_a_flag_is_taken_whole_never_by_a_prefix(self):
        a = sid()
        for argv in (("assign", "--class", "needed", "--title", "x", "--body", "the body's text"),
                     ("assign", "--class", "needed", "--tit", "x")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv, session=a)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("--bod" if "--body" in argv else "--title", err)   # refused, not read as another flag
        self.assertFalse(os.path.exists(self.path()))

    def test_each_verb_answers_help_with_its_flags_and_changes_nothing(self):
        def home():
            root = os.environ["SMINOS_HOME"]
            return sorted((os.path.relpath(os.path.join(d, n), root), os.stat(os.path.join(d, n)).st_mode)
                          for d, dirs, files in os.walk(root) for n in dirs + files) + [("", os.stat(root).st_mode)]
        os.chmod(os.environ["SMINOS_HOME"], 0o755)   # a root the migration would tighten: help must not migrate
        before = home()
        for verb, flag in (("assign", "--body-file"), ("revise", "--no-tags"), ("comment", "--key"),
                           ("withdraw", "--reason"), ("reopen", "--comment"), ("show", "--json"),
                           ("list", "--closed"), ("waiting", "--mine"), ("done", "--note"), ("decline", "--wake")):
            with self.subTest(verb=verb):
                code, out, err = self.t(verb, "--help", session=sid())
                self.assertEqual((code, err), (0, ""))
                self.assertIn("usage: sminos task %s" % verb, out)
                self.assertIn(flag, out)
        code, out, _ = self.t("--help")
        self.assertEqual(code, 0)
        self.assertIn("sminos task <verb> --help", out)
        self.assertEqual(home(), before, "help touched the home (a migration, the store)")
        self.assertIn("(not empty)", self.t("decline", "-h")[1])

    def test_two_assigns_at_once_from_two_processes_get_two_ids_and_neither_is_lost(self):
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID=sid())
        loop = 'for i in $(seq 15); do "$0" task assign --class optional --title "t $i" >/dev/null || exit 1; done'
        procs = [subprocess.Popen(["bash", "-c", loop, CLI], env=env) for _ in range(2)]
        self.assertEqual([p.wait(120) for p in procs], [0, 0])
        s = self.state()
        self.assertEqual(sorted(s["tasks"], key=tasks.task_number), ["t%d" % n for n in range(1, 31)])
        self.assertEqual((s["nextId"], s["seq"]), (31, 30))

    def test_a_kill_between_the_temporary_file_and_the_replace_leaves_the_store_as_it_was(self):
        s1 = sid()
        self.assign(s1)
        before = self.raw()
        with mock.patch.object(tasks.os, "replace", side_effect=Killed):
            with self.assertRaises(Killed):
                self.t("assign", "--class", "needed", "--title", "second", session=s1)
        self.assertEqual(self.raw(), before)
        self.assertTrue([n for n in os.listdir(tasks.tasks_dir()) if n.startswith(".tmp-")], "the dead step's file")
        self.assertEqual(self.assign(s1), "t2")
        self.assertFalse([n for n in os.listdir(tasks.tasks_dir()) if n.startswith(".tmp-")], "removed by the next")

    def test_the_same_line_twice_answers_the_first_verdict_whatever_the_target_became(self):
        s1 = sid()
        self.assign(s1)
        line = self.line(act="done", task="t1", revision=1, text="", wake=None)
        ended = {"session": s1, "thread": None, "project": None, "state": "ended", "runner": "terminal",
                 "wake": None, "why": "", "via": "self"}
        with mock.patch.object(tasks, "_target", return_value=ended):
            first = self.ok("act", stdin=line + "\n")
        self.assertEqual(json.loads(first)["told"], "ended")
        seq = self.state()["seq"]
        with mock.patch.object(tasks, "_target", return_value=dict(ended, state="running")):
            again = self.ok("act", stdin=line + "\n")
        self.assertEqual(again, first)
        self.assertEqual(self.state()["seq"], seq, "nothing changed")

    def test_a_command_waiting_behind_a_newer_writer_refuses_and_the_readers_still_read(self):
        s1 = sid()
        self.assign(s1)
        newer = self.state()
        newer["version"] = 2
        newer["tasks"]["t1"]["laterField"] = {"x": 1}
        with open(tasks.lock_path(), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proc = subprocess.Popen([CLI, "task", "assign", "--class", "needed", "--title", "x"],
                                    env=dict(os.environ, CLAUDE_CODE_SESSION_ID=s1), stderr=subprocess.PIPE, text=True)
            time.sleep(0.8)
            self.assertIsNone(proc.poll(), "it waits for the lock")
            tasks._replace(newer)
            fcntl.flock(lock, fcntl.LOCK_UN)
        _, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, err)
        self.assertIn("newer than this sminos writes", err)
        self.assertEqual(self.state()["version"], 2, "nothing written over it")
        for argv in (("show", "t1"), ("show", "t1", "--json"), ("list",), ("list", "--json"), ("waiting", "--json")):
            with self.subTest(argv=argv):
                self.assertEqual(self.t(*argv, session=s1)[0], 0)
        self.assertEqual(self.t("act", stdin=self.line(act="seen", task="t1", seq=1))[0], 1)

    def test_a_session_at_the_door_exits_3_and_changes_nothing(self):
        s1 = sid()
        self.assign(s1)
        before = self.raw()
        for argv, stdin in ((("act",), self.line(act="done", task="t1", revision=1, text="", wake=None)),
                            (("decline", "t1", "--reason", "no"), None), (("dismiss", "t1"), None)):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv, session=s1, stdin=stdin)
                self.assertEqual((code, out), (3, ""))
                self.assertIn("an agent's session does not make it for them", err)
        self.assertEqual(self.raw(), before)

    def test_a_call_with_one_bad_line_applies_nothing(self):
        s1 = sid()
        self.assign(s1)
        before = self.raw()
        good = self.line(act="done", task="t1", revision=1, text="", wake=None)
        for bad in ('{"v":1}', self.line(act="done", task="t1", revision=1, text="", wake=None, extra=1),
                    self.line(act="decline", task="t1", revision=1, text="", wake=None), "not json",
                    self.line(act="done", task="t1", revision=1, text="", wake=None).replace("null", "NaN"),
                    # Each field of its type exactly, checked before anything else looks at it.
                    self.line(act=["done"], task="t1", revision=1, text="", wake=None),
                    self.line(act={"done": 1}, task="t1"),
                    self.line(act="done", task="t1", revision=1, text="", wake=1),
                    self.line(act="done", task="t1", revision=1, text="", wake=0),
                    self.line(act="done", task="t1", revision=True, text="", wake=None),
                    self.line(act="done", task="t1", revision=1.0, text="", wake=None),
                    self.line(act="done", task="t1", revision=1, text=7, wake=None),
                    self.line(act="done", task=1, revision=1, text="", wake=None),
                    self.line(act="done", key=7, task="t1", revision=1, text="", wake=None),
                    self.line(act="done", task="t1", revision=1, text="", wake=None).replace('"v": 1', '"v": true'),
                    self.line(act="seen", task="t1", seq=True),
                    self.line(act="comment", task="t1", text=["x"], wake=None),
                    self.line(act="shown", task="t1", session=7, keys=["t1.1"]),
                    self.line(act="shown", task="t1", session=sid(), keys="t1.1"),
                    self.line(act="shown", task="t1", session=sid(), keys=[1]),
                    self.line(act="tell", task="t1", session=7, keys=["t1.1"]),
                    self.line(act="tell", task="t1", session=sid(), keys=[]),
                    self.line(act="tell", task="t1", session=sid()),
                    self.line(act="tell", task="t1", session=sid(), keys=["t1.1"], wake=None)):
            with self.subTest(bad=bad):
                self.assertEqual(self.t("act", stdin=good + "\n" + bad + "\n")[0], 2)
                self.assertEqual(self.raw(), before)
        self.assertEqual(self.t("act", stdin="\n".join([good] * 51))[0], 2, "at most fifty lines a call")

    def test_the_501st_open_task_is_refused_by_assign_and_by_reopen(self):
        s1 = sid()
        self.assign(s1)
        s = self.state()
        for n in range(2, 501):
            s["tasks"]["t%d" % n] = dict(s["tasks"]["t1"], id="t%d" % n)
        s["nextId"] = 501
        self.write_state(s)
        code, _, err = self.t("assign", "--class", "needed", "--title", "one more", session=s1)
        self.assertEqual(code, 3)
        self.assertIn("500 open", err)
        self.done("t500")
        self.assertEqual(self.assign(s1, title="the 500th open"), "t501")
        code, _, err = self.t("reopen", "t500", "--comment", "it failed", session=s1)
        self.assertEqual(code, 3)
        self.assertIn("500 open", err)
        self.assertEqual(self.state()["tasks"]["t500"]["state"], "done")

    def test_a_done_a_reopen_and_a_second_done_within_one_millisecond_print_in_that_order(self):
        s1 = sid()
        self.assign(s1)
        with mock.patch.object(tasks, "clock", return_value=time.time()):
            self.done("t1", "--note", "first")
            self.ok("reopen", "t1", "--comment", "still asks", session=s1)
            self.done("t1@2", "--note", "second")
        hist = [ln.strip() for ln in self.ok("show", "t1", session=s1).splitlines()
                if ln.strip().startswith(("done", "comment"))]
        self.assertEqual([h.split()[0] for h in hist], ["done", "comment", "done"])
        self.assertIn('"first"', hist[0])
        self.assertIn('"still asks"', hist[1])
        self.assertIn('"second"', hist[2])

    def test_a_reopened_task_is_open_and_not_listed_as_closed(self):
        s1 = sid()
        self.assign(s1)
        self.done("t1")
        self.ok("reopen", "t1", "--comment", "no", session=s1)
        t = self.state()["tasks"]["t1"]
        self.assertEqual((t["state"], t["closed"], t["revision"]), ("open", None, 2))
        self.assertFalse(tasks.closed_lately(t, time.time()))
        self.assertEqual(json.loads(self.ok("list", "--closed", "--json"))["tasks"], [])
        self.assertEqual([x["id"] for x in json.loads(self.ok("list", "--json"))["tasks"]], ["t1"])

    def test_a_refused_line_again_answers_its_refusal_whatever_the_store_became(self):
        """§3's retry promise, the first verdict whatever it was: a refusal is kept by its key like an
        application, so the same line again answers it and changes nothing."""
        s1 = sid()
        self.assign(s1)
        self.done("t1")
        late = self.line(act="done", task="t1", revision=1, text="late", wake=None)
        closed = json.loads(self.ok("act", stdin=late + "\n"))
        self.assertEqual((closed["verdict"], closed["state"]), ("closed", "done"))
        self.ok("reopen", "t1", "--comment", "still asks", session=s1)
        before = self.raw()
        self.assertEqual(json.loads(self.ok("act", stdin=late + "\n")), closed)
        self.assertEqual(self.raw(), before, "nothing applied, nothing changed")

    def test_the_humans_keyed_comment_refused_closed_stays_refused_after_a_reopen(self):
        s1 = sid()
        self.assign(s1)
        self.done("t1")
        key = str(uuidlib.uuid4())
        code, out, _ = self.t("comment", "t1", "which account?", "--key", key)
        self.assertEqual((code, json.loads(out)["verdict"]), (3, "closed"))
        self.ok("reopen", "t1", "--comment", "still asks", session=s1)
        before = self.raw()
        self.assertEqual(self.t("comment", "t1", "which account?", "--key", key)[:2], (code, out))
        self.assertEqual(self.raw(), before)
        self.assertEqual([c["by"] for c in self.state()["tasks"]["t1"]["comments"]].count("human"), 0)
        code, out, _ = self.t("comment", "t1", "which account?")          # a new key: a new act
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"))

    def test_a_done_on_an_id_not_yet_made_stays_unknown_once_it_is(self):
        s1 = sid()
        self.assign(s1)
        line = self.line(act="done", task="t2", revision=1, text="", wake=None)
        unknown = json.loads(self.ok("act", stdin=line + "\n"))
        self.assertEqual(unknown["verdict"], "unknown")
        self.assertEqual(self.state()["applied"][json.loads(line)["key"]]["task"], "t2", "kept under the id named")
        self.assign(s1, title="second")
        self.assertIn("t2", self.state()["tasks"])
        before = self.raw()
        self.assertEqual(json.loads(self.ok("act", stdin=line + "\n")), unknown)
        self.assertEqual(self.raw(), before)
        self.assertEqual(self.state()["tasks"]["t2"]["state"], "open")

    def test_a_door_line_where_there_is_no_store_makes_it_to_keep_its_verdict(self):
        line = self.line(act="done", task="t1", revision=1, text="", wake=None)
        unknown = json.loads(self.ok("act", stdin=line + "\n"))
        self.assertEqual(unknown["verdict"], "unknown")
        self.assign(sid())
        self.assertEqual(json.loads(self.ok("act", stdin=line + "\n")), unknown)
        self.assertEqual(self.state()["tasks"]["t1"]["state"], "open")

    def test_an_id_has_no_cap(self):
        s1 = sid()
        self.assign(s1)
        far = "t12345678901"
        v = json.loads(self.ok("act", stdin=self.line(act="done", task=far, revision=12345678901, text="",
                                                      wake=None) + "\n"))
        self.assertEqual((v["verdict"], v["task"]), ("unknown", far))
        code, _, err = self.t("show", far)
        self.assertNotEqual(code, 2, err)
        self.assertEqual(self.t("show", "t01")[0], 2)
        code, out, err = self.t("done", far + "@12345678901")
        self.assertEqual(json.loads(out)["verdict"], "unknown", err)

    def test_a_stamp_is_the_millisecond_its_second_is(self):
        t = 1764263999.9997
        self.assertEqual(tasks.stamp(t), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(1764263999)) + ".999Z")
        self.assertEqual(tasks.stamp(1764264000.0), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(1764264000)) +
                         ".000Z")

    def test_the_humans_comment_and_reason_are_held_to_the_doors_rule(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1, cls="optional", title="second")
        for argv in (("comment", "t1", "   "), ("decline", "t2", "--reason", " \t ")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv)
                self.assertEqual(code, 0, err)
                self.assertEqual(json.loads(out)["verdict"], "applied")
        for argv in (("comment", "t1", ""), ("decline", "t1", "--reason", "")):
            with self.subTest(argv=argv):
                self.assertEqual(self.t(*argv)[0], 2, "the empty string is no text, at the CLI as at the door")
        self.assertEqual(self.t("comment", "t1", " ", session=s1)[0], 0, "an agent's comment by the same rule")

    def test_show_prints_a_dones_note_and_a_declines_reason(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1, cls="optional", title="second")
        self.done("t1", "--note", "logged in with account B")
        self.assertEqual(json.loads(self.ok("decline", "t2", "--reason", "not mine"))["state"], "declined")
        self.assertIn('"logged in with account B"', self.ok("show", "t1", session=s1))
        self.assertIn('declined', self.ok("show", "t2", session=s1))
        self.assertIn('"not mine"', self.ok("show", "t2", session=s1))

    def test_the_readers_write_nothing_and_only_the_humans_text_show_sends_a_seen(self):
        s1 = sid()
        self.assign(s1)
        self.ok("revise", "t1", "--title", "changed", session=s1)
        before = self.raw()
        for _ in range(2):
            for argv in (("list", "--json"), ("show", "t1", "--json"), ("waiting", "--json"), ("list",), ("waiting",)):
                self.ok(*argv)
            self.ok("show", "t1", session=s1)
        self.assertEqual(self.raw(), before, "bytes and seq as they were")
        self.assertTrue(json.loads(self.ok("show", "t1", "--json"))["task"]["updated"])
        self.ok("show", "t1")
        s = self.state()
        self.assertEqual((s["seq"], s["tasks"]["t1"]["seenSeq"]), (3, 2), "a seen for the snapshot's seq")
        self.assertFalse(json.loads(self.ok("show", "t1", "--json"))["task"]["updated"])

    def test_the_json_readers_give_every_outcome_its_retold_mark_null_when_unset(self):
        """`retold` is in the store only once a tell sets it, and none written before the tell existed has it; the
        readers give it on every outcome and every waiting row."""
        s1 = sid()
        self.assign(s1)
        self.done("t1")
        self.assertNotIn("retold", self.state()["tasks"]["t1"]["outcomes"][0], "the store's shape is as it was")
        self.assertIsNone(json.loads(self.ok("show", "t1", "--json"))["task"]["outcomes"][0]["retold"])
        self.assertIsNone(json.loads(self.ok("list", "--all", "--json"))["tasks"][0]["outcomes"][0]["retold"])
        self.assertIsNone(json.loads(self.ok("waiting", "--json"))["waiting"][0]["retold"])
        s = self.state()
        s["tasks"]["t1"]["outcomes"][0]["retold"] = "2026-11-28T10:00:00.000Z"
        self.write_state(s)
        self.assertEqual(json.loads(self.ok("waiting", "--json"))["waiting"][0]["retold"],
                         "2026-11-28T10:00:00.000Z")

    def test_waiting_json_keeps_a_shown_outcome_still_owed_a_telling(self):
        """A shown outcome stays in `waiting --json` while its act asked for a wake, no tell has reopened it and
        nothing was appended; its row's `shown` says it was shown. The text form lists the unshown alone."""
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.done("t1")
        self.done("t2", "--no-wake")
        self.ok("shown", "--session", s1, "--keys", "t1.1,t2.1")

        def rows():
            return {r["key"]: r for r in json.loads(self.ok("waiting", "--json"))["waiting"]}
        got = rows()
        self.assertEqual(list(got), ["t1.1"], "the no-wake one is not owed")
        self.assertEqual(got["t1.1"]["shown"]["session"], s1)
        self.assertEqual(self.ok("waiting"), "", "the text form: what no start has shown")
        s = self.state()
        o = s["tasks"]["t1"]["outcomes"][0]
        for change in ({"send": {"state": "none", "at": o["at"], "why": "not-addressable"}},
                       {"retold": o["at"]}, {"send": {"state": "due", "since": o["at"], "seq": 9}}):
            with self.subTest(change=change):
                s["tasks"]["t1"]["outcomes"][0] = dict(o, **change)
                self.write_state(s)
                self.assertEqual(list(rows()), ["t1.1"] if change.get("send", {}).get("state") == "none" else [])
        self.assign(s1)
        self.done("t3")
        self.assertIsNone(rows()["t3.1"]["shown"], "an unshown row as before, its shown null")

    def test_a_tell_on_an_unknown_id_is_unknown_and_its_refusals_are_kept(self):
        """A tell's order: an unknown id first, then a session that is not the target, then one that does not run;
        each a first verdict kept by its key, no outcome changed."""
        s1 = sid()
        self.assign(s1)
        self.done("t1")
        for task_, session, want in (("t99", s1, ("unknown", None)), ("t1", sid(), ("refused", "not-target")),
                                     ("t1", s1, ("refused", "not-running"))):
            with self.subTest(want=want):
                before = self.state()
                line = self.line(act="tell", task=task_, session=session, keys=["t1.1"])
                v = json.loads(self.ok("act", stdin=line + "\n"))
                self.assertEqual((v["verdict"], v.get("reason")), want)
                after = self.state()
                self.assertEqual((after["seq"], after["tasks"]), (before["seq"] + 1, before["tasks"]))
                self.assertEqual(self.ok("act", stdin=line + "\n"), json.dumps(v, separators=(",", ":")) + "\n")

    def test_the_json_readers_name_a_known_project_raw_and_null_an_unknown_one(self):
        s1, _ = self.opened()
        self.assign(s1)
        self.done("t1")
        s = self.state()
        self.assertEqual(s["tasks"]["t1"]["project"], self.p.id)
        with mock.patch.object(sminos, "known_project",
                               side_effect=lambda pid: self.p._replace(name="Tools <b>\x1b[1m") if pid == self.p.id
                               else None):
            listed = json.loads(self.ok("list", "--all", "--json"))["tasks"][0]
            shown = json.loads(self.ok("show", "t1", "--json"))["task"]
            waiting = json.loads(self.ok("waiting", "--json"))["waiting"][0]
        for where, got in (("list", listed), ("show", shown)):
            self.assertEqual((got["project"], got["project_name"]), (self.p.id, "Tools <b>\x1b[1m"), where)
            self.assertEqual((got["target"]["project"], got["target"]["project_name"]),
                             (self.p.id, "Tools <b>\x1b[1m"), where)
        self.assertEqual((waiting["target"]["project"], waiting["target"]["project_name"]),
                         (self.p.id, "Tools <b>\x1b[1m"))
        s["tasks"]["t1"]["project"] = "1c0de000-0000-5000-8000-0000000000ff"   # a project this machine never knew
        self.write_state(s)
        got = json.loads(self.ok("show", "t1", "--json"))["task"]
        self.assertEqual((got["project"], got["project_name"]), ("1c0de000-0000-5000-8000-0000000000ff", None))
        self.assertEqual(got["target"]["project_name"], self.p.name, "the target's own project, still known")
        self.assign(sid())                                                     # a session in no project
        got = json.loads(self.ok("show", "t2", "--json"))["task"]
        self.assertEqual((got["project"], got["project_name"], got["target"]["project"],
                          got["target"]["project_name"]), (None, None, None, None))

    def test_a_reader_leaves_the_whole_home_as_it_was(self):
        """The readers run ahead of main's migration (which would make the root 0700, files 0600, former paths'
        links): every file and directory of HOME and SMINOS_HOME, its bytes and its mode, as it was. The human's
        text show changes the store alone (its `seen`)."""
        s1, _ = self.opened()
        self.assign(s1)
        self.done("t1")
        os.chmod(sminos.root(), 0o755)     # what a migration would put right, so a reader that ran one shows it

        def snapshot(skip=()):
            got = {}
            for top in (os.environ["HOME"], sminos.root()):
                for d, dirs, files in os.walk(top):
                    for n in dirs + files:
                        p = os.path.join(d, n)
                        if p in skip:
                            continue
                        st = os.lstat(p)
                        body = b""
                        if os.path.isfile(p) and not os.path.islink(p):
                            with open(p, "rb") as f:
                                body = f.read()
                        got[p] = (st.st_mode, hashlib.sha256(body).hexdigest(), os.path.islink(p) and os.readlink(p))
                got[top] = (os.lstat(top).st_mode,)
            return got
        before = snapshot()
        for argv in (("list",), ("list", "--json"), ("list", "--all"), ("show", "t1", "--json"), ("waiting",),
                     ("waiting", "--json"), ("waiting", "--mine")):
            with self.subTest(argv=argv):
                self.t(*argv, session=s1 if "--mine" in argv else None)
                self.assertEqual(snapshot(), before)
        self.ok("show", "t1")
        self.assertEqual(snapshot(skip={self.path()}), {p: v for p, v in before.items() if p != self.path()})

    def test_waiting_lists_an_outcome_of_a_task_closed_forty_days_ago(self):
        s1 = sid()
        self.assign(s1)
        with mock.patch.object(tasks, "clock", return_value=time.time() - 40 * DAY):
            self.done("t1")
        self.assertEqual([w["key"] for w in json.loads(self.ok("waiting", "--json"))["waiting"]], ["t1.1"])
        self.assertEqual(json.loads(self.ok("list", "--closed", "--json"))["tasks"], [], "past its 30 days")
        self.assertIn("t1.1  marked t1 done", self.ok("waiting"))

    def test_waiting_mine_lists_the_twenty_first_outcome_the_start_line_counts(self):
        s1, s2 = sid(), sid()
        for n in range(21):
            self.assign(s1, cls="optional", title="t%d" % n)
            self.done("t%d" % (n + 1))
        self.assign(s2)
        self.done("t22")
        out = self.ok("remind", "--session", s1)
        self.assertEqual(out.splitlines()[0].split(), ["t%d.1" % n for n in range(1, 21)])
        self.assertIn("(and 1 more: sminos task waiting --mine)", out)
        mine = json.loads(self.ok("waiting", "--mine", "--json", session=s1))["waiting"]
        self.assertEqual([w["key"] for w in mine], ["t%d.1" % n for n in range(1, 22)])
        self.assertEqual(self.t("waiting", "--mine")[0], 3, "--mine needs a session")

    def test_done_exits_3_on_a_stale_revision_and_prints_the_verdict(self):
        s1 = sid()
        self.assign(s1)
        self.ok("revise", "t1", "--class", "needed", session=s1)
        code, out, err = self.t("done", "t1")
        self.assertEqual(code, 3)
        v = json.loads(out)
        self.assertEqual((v["verdict"], v["revision"], v["state"]), ("stale", 2, "open"))
        self.assertTrue(err.startswith("key "))

    def test_done_with_a_key_twice_applies_once_and_a_comment_without_one_twice_makes_two(self):
        s1 = sid()
        self.assign(s1)
        key = str(uuidlib.uuid4())
        first = self.t("done", "t1", "--key", key)
        self.assertEqual(self.t("done", "t1", "--key", key), first)
        self.assertEqual(first[2], "key %s\n" % key)
        self.assertEqual(len(self.state()["tasks"]["t1"]["outcomes"]), 1)
        self.assign(s1, title="second")
        self.ok("comment", "t2", "the same words")
        self.ok("comment", "t2", "the same words")
        self.assertEqual([c["text"] for c in self.state()["tasks"]["t2"]["comments"]], ["the same words"] * 2)
        code, out, _ = self.t("done", "t1", "--key", key, "--note", "other")
        self.assertEqual((code, json.loads(out)["reason"]), (3, "key-reused"))

    def test_the_key_is_printed_before_anything_is_applied(self):
        s1 = sid()
        self.assign(s1)
        seen = []
        real = tasks.apply_line

        def check(line, memo=None):
            seen.append(sys.stderr.getvalue())
            return real(line, memo)
        with mock.patch.object(tasks, "apply_line", side_effect=check):
            self.t("done", "t1")
        self.assertTrue(seen and seen[0].startswith("key "), seen)

    def test_an_agents_verbs_need_a_session_and_the_humans_refuse_one(self):
        self.assertEqual(self.t("assign", "--class", "needed", "--title", "x")[0], 3)
        s1 = sid()
        self.assign(s1)
        for argv in (("revise", "t1", "--title", "y"), ("withdraw", "t1")):
            self.assertEqual(self.t(*argv)[0], 3, argv)
        for bad in (("--title", ""), ("--title", "a\nb"), ("--title", "x" * 201), ("--tag", "Bad Tag"),
                    ("--due", "2027-02-30"), ("--asker-agent", "a b")):
            with self.subTest(bad=bad):
                self.assertEqual(self.t("assign", "--class", "needed", *(bad if bad[0] == "--title" else
                                                                         ("--title", "ok") + bad), session=s1)[0], 2)
        self.assertEqual(self.t("revise", "t1", session=s1)[0], 2, "nothing given")

    def test_assign_records_the_subagent_and_reduces_its_name(self):
        s1 = sid()
        self.ok("assign", "--class", "blocking", "--title", "x", "--asker-agent", "a1b2c3d4e5f60718",
                "--asker-name", 'code "review" agent', session=s1)
        self.assertEqual(self.state()["tasks"]["t1"]["askers"][0]["agent"],
                         {"id": "a1b2c3d4e5f60718", "name": "code-review-agent"})


# ------------------------------------------------------------ the start line


class StartLine(Board):
    def test_remind_for_nothing_open_tasks_and_waiting_outcomes(self):
        s1 = sid()
        self.assign(s1)
        self.assertEqual(self.ok("remind", "--session", sid()), "\n", "nothing: an empty first line")
        self.assertEqual(self.ok("remind", "--session", s1), "\nTasks you assigned to the human: 1 open (1 blocking).\n")
        self.done("t1")
        self.assertEqual(self.ok("remind", "--session", s1), "t1.1\nThe human acted on tasks you assigned: marked t1 "
                                                             "done. Read one: sminos task show t1\n")
        self.assertFalse(os.path.exists(os.path.join(sminos.root(), "daemon", "identity.json")), "no enrollment")

    def test_more_than_twenty_are_counted_and_the_rest_named_at_the_next_start(self):
        s1 = sid()
        for n in range(1, 24):
            self.assign(s1, cls="optional", title="t%d" % n)
            self.done("t%d" % n)
        out = self.ok("remind", "--session", s1).splitlines()
        self.assertEqual(len(out[0].split()), 20)
        self.assertIn("(and 3 more: sminos task waiting --mine)", out[1])
        self.ok("shown", "--session", s1, "--keys", ",".join(out[0].split()))
        out = self.ok("remind", "--session", s1).splitlines()
        self.assertEqual(out[0].split(), ["t21.1", "t22.1", "t23.1"])
        self.assertNotIn("more", out[1])

    def test_a_fork_is_told_and_its_line_holds_no_title_or_body(self):
        s1 = sid()
        self.ok("assign", "--class", "blocking", "--title", TITLE, "--body-file", "-", session=s1, stdin=BODY)
        out = self.ok("remind", "--session", sid(), "--source", "fork")
        self.assertEqual(out, "\n" + tasks.FORK + "\n")
        self.done("t1", "--note", "the human's note")
        for session, source in ((s1, "startup"), (s1, "compact"), (sid(), "fork")):
            out = self.ok("remind", "--session", session, "--source", source)
            for words in (TITLE, BODY, "the human's note"):
                self.assertNotIn(words, out)

    def test_with_25_waiting_another_deliverer_marks_first_and_this_start_marks_nothing_more(self):
        for mark in ("another start", "the door"):
            with self.subTest(mark=mark):
                self.fresh()
                s1 = sid()
                for n in range(1, 26):
                    self.assign(s1, cls="optional", title="t%d" % n)
                    self.done("t%d" % n)
                named = self.ok("remind", "--session", s1).splitlines()[0].split()
                self.assertEqual(named, ["t%d.1" % n for n in range(1, 21)])
                if mark == "another start":
                    self.ok("shown", "--session", s1, "--keys", ",".join(named))
                else:
                    for n in range(1, 21):
                        self.ok("act", stdin=self.line(act="shown", task="t%d" % n, session=s1, keys=["t%d.1" % n]))
                self.assertEqual(self.ok("shown", "--session", s1, "--keys", ",".join(named)), "\n")
                left = [w["key"] for w in json.loads(self.ok("waiting", "--json"))["waiting"]]
                self.assertEqual(left, ["t%d.1" % n for n in range(21, 26)])

    def test_shown_for_a_session_no_longer_a_keys_target_marks_nothing(self):
        s1, s2 = sid(), sid()
        tid = self.thread(s1)
        self.assign(s1)
        self.done("t1")
        self.pair(s1, s2, thread=self.thread(s2, stopped=True))
        self.assertEqual(self.target()["session"], s2)
        self.assertEqual(self.ok("shown", "--session", s1, "--keys", "t1.1"), "\n")
        v = json.loads(self.ok("act", stdin=self.line(act="shown", task="t1", session=s1, keys=["t1.1"])))
        self.assertEqual(v["keys"], [])
        self.assertIsNone(self.state()["tasks"]["t1"]["outcomes"][0]["shown"])
        self.assertTrue(tid)


# ------------------------------------------------------------ what the mod reads (M4, §4)


class Status(Board):
    def status(self, session):
        return json.loads(self.ok("status", "--session", session, "--json"))

    def register(self, name="mawsd", url="http://tasks.localhost:47590/board/", reach="local", age=0, pid=None):
        d = os.path.join(tasks.tasks_dir(), "surfaces")
        os.makedirs(d, exist_ok=True)
        sminos.write_json(os.path.join(d, name + ".json"), {"v": 1, "name": name, "url": url, "reach": reach,
                                                            "pid": pid or os.getpid(),
                                                            "heartbeatAt": tasks.stamp(time.time() - age)})

    def test_no_store_answers_nothing_open_and_makes_nothing(self):
        s1 = sid()
        self.assertEqual(self.status(s1), {"v": 1, "seq": 0, "open": {"count": 0, "blocking": 0}, "mine": [],
                                           "board": None})
        self.assertFalse(os.path.exists(tasks.tasks_dir()))

    def test_open_counts_the_targets_tasks_and_mine_its_own_open_blocking_ones_newest_first(self):
        s1, s2 = sid(), sid()
        self.assign(s1, title="first")
        self.assign(s1, cls="needed")
        self.assign(s2)
        self.assign(s1, title="third")
        self.assign(s1, title="closed")
        self.done("t5")
        got = self.status(s1)
        self.assertEqual(got["open"], {"count": 3, "blocking": 2})
        self.assertEqual([(m["id"], m["title"]) for m in got["mine"]], [("t4", "third"), ("t1", "first")])
        self.assertEqual(got["mine"][0]["born"], self.state()["tasks"]["t4"]["born"])
        self.assertEqual(got["seq"], self.state()["seq"])
        self.assertEqual(self.status(s2)["open"], {"count": 1, "blocking": 1})

    def test_mine_is_the_newest_fifty(self):
        s1 = sid()
        for n in range(55):
            self.assign(s1, title="t%d" % n)
        got = self.status(s1)
        self.assertEqual(got["open"], {"count": 55, "blocking": 55})
        self.assertEqual([m["id"] for m in got["mine"]], ["t%d" % n for n in range(55, 5, -1)])

    def test_a_successor_counts_the_tasks_it_answers_for_and_notifies_none_of_them(self):
        s1, s2 = sid(), sid()
        self.thread(s1)
        self.assign(s1)
        self.session(sid=s2)
        self.pair(s1, s2, thread=self.thread(s2))
        got = self.status(s2)
        self.assertEqual((got["open"], got["mine"]), ({"count": 1, "blocking": 1}, []))
        self.assertEqual(self.status(s1)["open"], {"count": 0, "blocking": 0})
        self.assertEqual([m["id"] for m in self.status(s1)["mine"]], ["t1"], "it assigned it all the same")

    def test_the_board_is_a_live_registration_by_the_sheets_rule(self):
        s1 = sid()
        self.register()
        self.assertEqual(self.status(s1)["board"], {"url": "http://tasks.localhost:47590/board/"}, "as registered")
        for case, kw in (("an old heartbeat", {"age": 31}), ("a process gone", {"pid": 2 ** 22 + 12345})):
            with self.subTest(case=case):
                self.register(**kw)
                self.assertIsNone(self.status(s1)["board"])
        self.register(reach="local")
        with mock.patch.dict(os.environ, {"SSH_CONNECTION": "a b c d"}):
            self.assertIsNone(self.status(s1)["board"], "a local page does not suit a session over SSH")
            self.register("other", url="https://board.example/t", reach="remote")
            self.assertEqual(self.status(s1)["board"], {"url": "https://board.example/t"})
        self.register("other", url="https://board.example/t", reach="remote")
        self.assertEqual(self.status(s1)["board"], {"url": "http://tasks.localhost:47590/board/"}, "mawsd first")
        with open(os.path.join(tasks.tasks_dir(), "surfaces", "torn.json"), "w") as f:
            f.write("{")
        d = os.path.join(tasks.tasks_dir(), "surfaces")
        sminos.write_json(os.path.join(d, "baddate.json"), {"v": 1, "name": "baddate", "url": "http://x", "reach": "local",
                                                            "pid": os.getpid(), "heartbeatAt": "2026-02-30T00:00:00.000Z"})
        self.register("bigpid", url="http://y", pid=2 ** 70)
        self.assertEqual(self.status(s1)["board"], {"url": "http://tasks.localhost:47590/board/"})

    def test_it_answers_json_alone_and_needs_a_session(self):
        self.assertEqual(self.t("status", "--session", sid())[0], 2)
        self.assertEqual(self.t("status", "--json")[0], 2)
        self.assertEqual(self.t("status", "--session", "nope", "--json")[0], 2)
        self.assertNotIn("status", self.ok("--help"))

    def test_it_writes_nothing_and_runs_no_migration(self):
        s1 = sid()
        self.assign(s1)
        before = self.raw()
        with mock.patch.object(sminos, "migrate", side_effect=AssertionError("migrated")):
            self.status(s1)
            self.status(s1)
        self.assertEqual(self.raw(), before)

    def test_it_reads_no_membership_and_no_wake(self):
        # Every live session's timer runs it: a full target's project and wake cost a parse of the member's whole
        # project log each (seconds a call on a machine of long logs), and status compares sessions alone.
        s1, s2 = sid(), sid()
        self.thread(s1)
        self.assign(s1)
        self.session(sid=s2)
        self.pair(s1, s2, thread=self.thread(s2))
        with mock.patch.object(sminos, "member_project_now", side_effect=AssertionError("a membership read")), \
                mock.patch.object(sminos, "member_row", side_effect=AssertionError("a membership read")), \
                mock.patch.object(sminos, "wake_here", side_effect=AssertionError("a wake read")):
            self.assertEqual(self.status(s2)["open"], {"count": 1, "blocking": 1})
            self.assertEqual(self.status(s1)["open"], {"count": 0, "blocking": 0})


# ------------------------------------------------------------ the target and the asker's rights


class Targets(Board):
    def asked(self, live=True, **thread):
        """A session with a thread record (and a process when `live`) that assigned t1."""
        s1 = sid()
        if live:
            self.session(sid=s1)
        tid = self.thread(s1, **thread)
        self.assign(s1)
        self.assertEqual(self.state()["tasks"]["t1"]["askers"][0]["thread"], tid)
        return s1, tid

    def assertTarget(self, session, state, via="self", runner="terminal"):
        got = self.target()
        self.assertEqual((got["session"], got["state"], got["via"], got["runner"]), (session, state, via, runner))
        return got

    def test_a_running_thread(self):
        s1, tid = self.asked()
        got = self.assertTarget(s1, "running")
        self.assertEqual(got["thread"], tid)

    def test_a_stopped_thread_with_and_without_its_stop_mark_to_be_woken_and_held(self):
        for mark in (False, True):
            with self.subTest(mark=mark):
                self.fresh()
                s1, _ = self.asked(live=False, stopped=mark)
                with mock.patch.object(sminos, "wake_here", return_value=("woken", "")):
                    self.assertEqual(self.assertTarget(s1, "stopped")["wake"], "woken")
                    self.assertIn("(stopped, to be woken)", self.ok("list"))
                with mock.patch.object(sminos, "wake_here", return_value=("held", "mode")):
                    got = self.assertTarget(s1, "stopped")
                    self.assertEqual((got["wake"], got["why"]), ("held", "mode"))
                    self.assertIn("(stopped, held: mode)", self.ok("list"))

    def test_an_ended_thread_even_while_its_process_runs(self):
        s1, tid = self.asked(live=False)
        self.thread(s1, ended=True, tid=tid)
        self.assertTarget(s1, "ended")
        self.session(sid=s1)
        self.assertTarget(s1, "ended")
        self.assertEqual(json.loads(self.ok("done", "t1").strip())["told"], "ended")

    def test_a_retired_and_purged_thread_is_gone(self):
        s1, tid = self.asked(live=False)
        self.unthread(tid)
        self.assertTarget(s1, "gone")

    def test_a_cleared_thread_with_a_running_a_stopped_and_an_unrecorded_successor(self):
        for case in ("running", "stopped", "unrecorded"):
            with self.subTest(case=case):
                self.fresh()
                s1, _ = self.asked(live=False)
                s2 = sid()
                if case != "stopped":
                    self.session(sid=s2)
                t2 = self.thread(s2) if case != "unrecorded" else None
                self.pair(s1, s2, thread=t2)
                self.assertTarget(s2, "running" if case != "stopped" else "stopped", via="cleared")
                self.assertTrue(self.asker(s2), "the successor may revise")
                self.assertTrue(self.asker(s1), "and the thread's current session still")

    def test_a_dead_successor_leaves_the_task_with_the_conversation_before_it(self):
        for case in ("ended", "purged, bound", "retired, unbound", "gone, unbound"):
            with self.subTest(case=case):
                self.fresh()
                s1, _ = self.asked(live=False)
                s2 = sid()
                t2 = None
                if case == "ended":
                    t2 = self.thread(s2, ended=True)
                elif case == "purged, bound":
                    t2 = self.thread(s2)
                    self.unthread(t2)
                elif case == "retired, unbound":
                    self.session(sid=s2)
                self.pair(s1, s2, thread=t2)
                with mock.patch.object(sminos, "last_project", return_value=self.p), \
                        mock.patch.object(sminos, "retired_in_log", return_value=True):
                    self.assertTarget(s1, "stopped")
                    self.assertFalse(self.asker(s2))

    def test_a_successor_that_handed_off_is_followed_to_its_thread_and_not_its_old_id(self):
        s1, _ = self.asked(live=False)
        s2, s3 = sid(), sid()
        t2 = self.thread(s3, sessions=[s2, s3])
        self.pair(s1, s2, thread=t2)
        self.session(sid=s3)
        self.assertTarget(s3, "running", via="cleared")
        self.thread(s2)              # the successor's old id opened again: a thread of its own
        self.session(sid=s2)
        self.assertTarget(s3, "running", via="cleared")
        self.assertEqual(self.t("revise", "t1", "--class", "needed", session=s2)[0], 3)
        self.assertEqual(self.t("revise", "t1", "--class", "needed", session=s3)[0], 0)

    def test_cleared_twice_and_forty_times_in_a_row(self):
        s1, _ = self.asked(live=False)
        chain = [s1] + [sid() for _ in range(40)]
        tids = {}
        for left, begun in zip(chain, chain[1:]):
            tids[begun] = self.thread(begun, ended=chain.index(begun) > 35)
            self.pair(left, begun, thread=tids[begun])
        self.assertTarget(chain[35], "stopped", via="cleared")
        self.fresh()
        s1, _ = self.asked(live=False)
        s2, s3 = sid(), sid()
        self.pair(s1, s2, thread=self.thread(s2))
        self.pair(s2, s3, thread=self.thread(s3))
        self.assertTarget(s3, "stopped", via="cleared")

    def test_a_pair_that_loops_ends_the_chain(self):
        s1, t1 = self.asked(live=False)
        s2 = sid()
        self.pair(s1, s2, thread=self.thread(s2))
        self.pair(s2, s1, thread=t1)
        self.assertTarget(s2, "stopped", via="cleared")

    def test_the_left_session_opened_again_after_the_clear_and_still_held_by_the_clearing_process(self):
        s1, _ = self.asked(live=False)
        s2 = sid()
        self.pair(s1, s2, thread=self.thread(s2), at=tasks.stamp(time.time() - 60))
        _, proc = self.session(sid=s1, started=ms_ago(120))     # the clearing process, still on record for it
        self.assertTarget(s2, "stopped", via="cleared")
        self.end(proc)
        self.session(sid=s1, started=ms_ago(1))                 # its human opened it again
        self.assertTarget(s1, "running")
        self.assertTrue(self.asker(s1))

    def test_a_session_opened_again_and_cleared_again_goes_to_its_new_successor(self):
        s1, _ = self.asked(live=False)
        s2, s3 = sid(), sid()
        clearing = self.session(sid=s1, started=ms_ago(60))[1]
        self.session(sid=s2)
        tasks.cleared(s1, s2)                                    # the first clear
        self.assertTarget(s2, "running", via="cleared")
        self.end(clearing)
        time.sleep(0.01)
        self.session(sid=s1, started=ms_ago(0))                  # its human opened it again: rule 2
        self.assertTarget(s1, "running")
        self.session(sid=s3)
        tasks.cleared(s1, s3)                                    # and cleared it again: a new witnessed clear
        tasks.cleared(s1, s3)                                    # whose second writer changes nothing
        pair = self.state()["successors"][s1]
        self.assertEqual((pair["session"], pair["thread"]), (s3, None))
        self.assertTarget(s3, "running", via="cleared")
        self.assertTrue(self.asker(s3))
        self.ok("revise", "t1", "--class", "needed", session=s3)

    def test_a_pair_written_between_two_lines_of_a_call_is_read_by_the_second(self):
        s1, _ = self.asked()
        self.assign(s1, title="second")
        self.done("t1")
        self.done("t2")
        s2 = sid()
        self.session(sid=s2)
        time.sleep(0.01)
        lines = [self.line(act="shown", task=t, session=s1, keys=[t + ".1"]) for t in ("t1", "t2")]
        real = tasks.apply_line

        def between(line, memo=None):
            got = real(line, memo)
            if line["task"] == "t1":
                tasks.cleared(s1, s2)                            # a /clear lands between the two steps
            return got
        with mock.patch.object(tasks, "apply_line", side_effect=between):
            out = [json.loads(x) for x in self.ok("act", stdin="\n".join(lines) + "\n").splitlines()]
        self.assertEqual([v["keys"] for v in out], [["t1.1"], []], "the second marks against the new target")
        self.assertIsNone(self.state()["tasks"]["t2"]["outcomes"][0]["shown"])

    def test_a_hand_off_between_two_shown_lines_is_read_by_the_second(self):
        """A hand-off moves the thread's current session and leaves the pairs alone: the second `shown` resolves its
        target afresh in its own step, and the session the outcome no longer belongs to marks nothing."""
        s1, tid = self.asked()
        self.assign(s1, title="second")
        self.done("t1")
        self.done("t2")
        s3 = sid()
        self.session(sid=s3)
        lines = [self.line(act="shown", task=t, session=s1, keys=[t + ".1"]) for t in ("t1", "t2")]
        real = tasks.apply_line

        def between(line, memo=None):
            got = real(line, memo)
            if line["task"] == "t1":
                self.thread(s3, sessions=[s1, s3], tid=tid)       # the thread went on in s3
            return got
        with mock.patch.object(tasks, "apply_line", side_effect=between):
            out = [json.loads(x) for x in self.ok("act", stdin="\n".join(lines) + "\n").splitlines()]
        self.assertEqual([v["keys"] for v in out], [["t1.1"], []])
        self.assertIsNone(self.state()["tasks"]["t2"]["outcomes"][0]["shown"])

    def test_a_session_that_took_the_left_ones_alias_is_no_successor(self):
        s1, _ = self.asked(live=False)
        s2, s9 = sid(), sid()
        self.pair(s1, s2, thread=self.thread(s2))
        self.thread(s9)
        self.session(sid=s9, name="alpha")
        self.assertTarget(s2, "stopped", via="cleared")
        self.assertFalse(self.asker(s9))

    def test_a_session_with_no_thread_is_its_own_asker_whatever_it_becomes(self):
        s1 = sid()
        self.assign(s1)
        self.assertIsNone(self.state()["tasks"]["t1"]["askers"][0]["thread"])
        self.assertTarget(s1, "gone")
        self.session(sid=s1)
        self.assertTarget(s1, "running")
        s2 = sid()
        self.thread(s1)                                         # later a member, then cleared
        self.pair(s1, s2, thread=self.thread(s2))
        self.session(sid=s2)
        self.assertTarget(s1, "running")
        self.assertFalse(self.asker(s2))
        self.assertFalse(self.asker(sid()), "a second session with no thread")

    def test_the_seat_before_and_a_fork_are_no_askers(self):
        s0, s1 = sid(), sid()
        self.thread(s1, sessions=[s0, s1])
        self.session(sid=s1)
        self.assign(s1)
        fork = sid()
        self.thread(fork)
        self.session(sid=fork)
        self.assertTrue(self.asker(s1))
        self.assertFalse(self.asker(s0), "a session that filled the seat before")
        self.assertFalse(self.asker(fork), "a fork is a thread of its own")

    def test_a_lane_b_session_whose_process_is_gone_and_records_that_cannot_be_read(self):
        s1, tid = self.asked(live=False)
        self.lane_b(s1)
        self.assertTarget(s1, "gone", runner="maws")
        self.assertIn("(run by MAWS)", self.ok("list"))
        v = json.loads(self.ok("done", "t1", "--wake").strip())
        self.assertEqual(v["told"], "maws")
        with open(os.path.join(sminos.root(), "session-records", s1 + ".json"), "w") as f:
            f.write("{not a record")
        self.assertEqual(self.target()["state"], "unknown")
        os.unlink(os.path.join(sminos.root(), "session-records", s1 + ".json"))
        with open(os.path.join(threads.store_dir(), tid + ".json"), "w") as f:
            f.write("{not a record")
        sminos.forget_caches()
        self.assertEqual(self.target()["state"], "unknown")

    def test_the_target_is_resolved_once_for_each_distinct_asker_of_a_call(self):
        s1, _ = self.asked()
        for n in range(4):
            self.assign(s1, title="more %d" % n)
        with mock.patch.object(tasks, "_describe", wraps=tasks._describe) as describe:
            self.ok("list", "--json")
        self.assertEqual(describe.call_count, 1)
        lines = "".join(self.line(act="done", task="t%d" % n, revision=1, text="", wake=None) + "\n"
                        for n in range(1, 6))
        with mock.patch.object(tasks, "_describe", wraps=tasks._describe) as describe:
            self.ok("act", stdin=lines)
        self.assertEqual(describe.call_count, 1, "one target memo for the call's lines")


# ------------------------------------------------------------ a real /clear


class ClearedPair(Board):
    NEW = "11111111-2222-4333-8444-555555555555"

    def setUp(self):
        super().setUp()
        self.old, self.proc = self.opened(started=int((time.time() - 30) * 1000))
        self.assign(self.old)
        self.env = {"CLAUDE_PID": str(self.proc.pid), "CLAUDE_CODE_SESSION_ID": self.NEW}

    def note(self):
        hook = os.path.join(os.path.dirname(HERE), "hooks", "smns-cleared.sh")
        subprocess.run([hook], input=json.dumps({"session_id": self.old, "reason": "clear",
                                                 "hook_event_name": "SessionEnd"}),
                       text=True, capture_output=True, env={**os.environ, "CLAUDE_PID": str(self.proc.pid)})
        self.peer_set(self.proc, sessionId=self.NEW)

    def record(self):
        self.hook(self.NEW, source="clear", env=self.env)

    def remind(self):
        return self.ok("remind", "--session", self.NEW, "--source", "clear", env=self.env)

    def test_the_record_hook_writes_the_pair_before_it_releases_the_alias(self):
        self.note()
        at_release = []
        real = sminos.release_alias

        def release(*a, **k):
            at_release.append(self.old in self.state()["successors"])
            return real(*a, **k)
        with mock.patch.object(sminos, "release_alias", side_effect=release):
            self.record()
        self.assertEqual(at_release, [True])
        pair = self.state()["successors"][self.old]
        self.assertEqual(pair["session"], self.NEW)
        self.assertEqual(threads.get(threads.thread_of(self.old)["thread"])["released"]["alias"], "alpha")
        self.assertEqual(self.target()["session"], self.NEW)

    def test_the_pair_is_written_once_whichever_hook_runs_first(self):
        for remind_first in (True, False):
            with self.subTest(remind_first=remind_first):
                if not remind_first:
                    self.fresh()     # setUp again: a session opened, its task assigned
                self.note()
                if remind_first:
                    self.remind()
                    first = self.state()["successors"][self.old]
                    self.record()
                else:
                    self.record()
                    first = self.state()["successors"][self.old]
                    self.remind()
                now = self.state()["successors"]
                self.assertEqual(list(now), [self.old])
                self.assertEqual((now[self.old]["session"], now[self.old]["at"]), (self.NEW, first["at"]),
                                 "the pair the first wrote, not replaced")
                self.ok("shown", "--session", self.NEW, "--keys", "", env=self.env)   # the start hook's second call
                self.assertEqual(self.state()["successors"][self.old]["thread"],
                                 threads.current_record(self.NEW, fresh=True)["thread"],
                                 "bound to the new session's thread by its own step")
                self.assertEqual(self.target()["session"], self.NEW)

    def test_remind_alone_writes_the_pair_when_the_record_hook_was_cut_short(self):
        self.note()
        out = self.remind()
        self.assertEqual(self.state()["successors"][self.old]["session"], self.NEW)
        self.assertIn("Tasks you assigned to the human: 1 open (1 blocking).", out)

    def held(self, seconds):
        """The store's lock held by another holder (its own open file) for `seconds`, from a thread."""
        lock = open(tasks.lock_path(), "a")
        fcntl.flock(lock, fcntl.LOCK_EX)

        def let_go():
            time.sleep(seconds)
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        th = threading.Thread(target=let_go)
        th.start()
        self.addCleanup(th.join)
        return th

    def test_remind_at_a_clear_waits_past_the_hooks_short_wait_to_write_the_pair(self):
        self.note()
        self.held(tasks.HOOK_LOCK_WAIT + 1)
        began = time.time()
        self.remind()
        self.assertGreater(time.time() - began, tasks.HOOK_LOCK_WAIT, "it waited")
        self.assertEqual(self.state()["successors"][self.old]["session"], self.NEW)

    def test_the_record_hook_writes_the_pair_past_its_own_deadline_and_still_releases_the_alias(self):
        """The record's timer (run_record's, here 1.5 s) is paused while the pair waits for the lock (2.5 s), so
        neither the pair nor the release after it is cut short."""
        import signal
        self.note()
        self.held(2.5)
        previous = signal.signal(signal.SIGALRM, sminos._record_expired)
        signal.setitimer(signal.ITIMER_REAL, 1.5)
        try:
            self.record()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        self.assertEqual(self.state()["successors"][self.old]["session"], self.NEW)
        self.assertEqual(threads.get(threads.thread_of(self.old)["thread"])["released"]["alias"], "alpha")

    def test_the_record_hook_keeps_the_releases_budget_after_waiting_for_the_board(self):
        """Through the hook's own entry (smns-record.sh, `sminos record`, run_record's deadline at 2 s): the board's
        lock held 3.5 s, and as it is let go the thread store's lock (which the release's journaled change on a
        record its human opened takes, until the record's deadline) held 1 s more. The pair waits out the first; the release still has the budget
        it had before the pair, so it waits out the second and the alias is released."""
        self.note()
        left_thread = threads.thread_of(self.old)["thread"]
        board = open(tasks.lock_path(), "a")
        fcntl.flock(board, fcntl.LOCK_EX)
        store = open(os.path.join(threads.store_dir(), ".lock"), "a")

        def let_go():
            time.sleep(3.5)
            fcntl.flock(store, fcntl.LOCK_EX)      # the hook is waiting for the board by now, past its own locks
            fcntl.flock(board, fcntl.LOCK_UN)
            time.sleep(1)
            fcntl.flock(store, fcntl.LOCK_UN)
        th = threading.Thread(target=let_go)
        th.start()
        self.addCleanup(board.close)
        self.addCleanup(store.close)
        payload = {"session_id": self.NEW, "transcript_path": os.path.join(self.home, "t-%s.jsonl" % self.NEW),
                   "cwd": self.root, "hook_event_name": "SessionStart", "source": "clear"}
        hook = os.path.join(os.path.dirname(HERE), "hooks", "smns-record.sh")
        subprocess.run([hook], input=json.dumps(payload), text=True, capture_output=True, timeout=60,
                       env={**os.environ, **self.env, "SMNS_RECORD_TIMEOUT": "2"})
        th.join()
        sminos.forget_caches()
        log = os.path.join(sminos.root(), "daemon.log")
        with open(log) if os.path.exists(log) else contextlib.nullcontext(io.StringIO()) as f:
            said = f.read()
        self.assertEqual(self.state()["successors"][self.old]["session"], self.NEW, said)
        self.assertEqual((threads.get(left_thread).get("released") or {}).get("alias"), "alpha", said)
        self.assertIsNotNone(threads.current_record(self.NEW, fresh=True), "the join after it, made: " + said)
        self.assertEqual(said, "", "nothing skipped")

    def run_hook(self, name, env=None):
        """One of the plugin's SessionStart hooks run as the engine runs it, on the new session's /clear payload."""
        payload = {"session_id": self.NEW, "transcript_path": os.path.join(self.home, "t-%s.jsonl" % self.NEW),
                   "cwd": self.root, "hook_event_name": "SessionStart", "source": "clear"}
        hook = os.path.join(os.path.dirname(HERE), "hooks", name)
        done = subprocess.run([hook], input=json.dumps(payload), text=True, capture_output=True, timeout=60,
                              env={**os.environ, **self.env, **(env or {})})
        sminos.forget_caches()
        return done

    def test_the_task_hook_before_the_join_and_the_record_hook_binds_the_pair_after_it(self):
        """The task hook's remind and shown both run before the record hook has joined the new session (no
        thread to bind to yet); the record hook's join makes the thread, and the pair is bound to it there: the
        successor that stops before its next task verb is still the target."""
        self.note()
        self.run_hook("smns-tasks.sh")
        pair = self.state()["successors"][self.old]
        self.assertEqual((pair["session"], pair["thread"]), (self.NEW, None), "no thread to bind to yet")
        self.run_hook("smns-record.sh")
        made = threads.current_record(self.NEW, fresh=True)
        self.assertIsNotNone(made, "the join made the new session's thread")
        self.assertEqual(self.state()["successors"][self.old]["thread"], made["thread"])
        self.assertEqual(self.target()["session"], self.NEW)

    def test_a_diagnostic_that_cannot_be_written_skips_neither_the_release_nor_the_join(self):
        self.note()
        with mock.patch.object(tasks, "cleared", side_effect=RuntimeError("the store")), \
                mock.patch.object(sminos, "daemon_log", side_effect=OSError("the log")):
            self.record()
        self.assertEqual(threads.get(threads.thread_of(self.old)["thread"])["released"]["alias"], "alpha")
        self.assertIsNotNone(threads.current_record(self.NEW, fresh=True), "the join after it")

    def test_shown_with_nothing_to_mark_or_bind_takes_no_lock(self):
        self.held(4)
        began = time.time()
        self.assertEqual(self.ok("shown", "--session", self.old, "--keys", ""), "\n")
        self.assertLess(time.time() - began, 2, "it read the store and stopped, the lock held elsewhere")

    def test_no_store_no_pair(self):
        os.unlink(self.path())
        self.note()
        self.record()
        self.remind()
        self.assertFalse(os.path.exists(self.path()), "nothing is made")


# ------------------------------------------------------------ the times and the human's reopen (B6's M1)

T0 = float(int(time.time()) // 60 * 60 - 7200)   # a fixed clock, within the 30 days a closed task is listed;
#                                                   each step below runs a minute after the one before


def at_(n):
    return tasks.stamp(T0 + 60 * n)


class Times(Board):
    """W1: one stored time, `updatedAt`, written by every step that changes a task and by no other; the readers
    give it always, as the later of the stored value and every time the task carries."""

    def at(self, n, *argv, **kw):
        with mock.patch.object(tasks, "clock", return_value=T0 + 60 * n):
            return self.t(*argv, **kw)

    def ok_at(self, n, *argv, **kw):
        code, out, err = self.at(n, *argv, **kw)
        self.assertEqual(code, 0, err)
        return out

    def updated_at(self, tid="t1"):
        return self.state()["tasks"][tid].get("updatedAt")

    def test_each_changing_step_sets_it_to_its_own_time(self):
        s1 = sid()
        self.ok_at(0, "assign", "--class", "blocking", "--title", TITLE, session=s1)
        self.assertEqual(self.updated_at(), at_(0), "an assign: equal to createdAt")
        self.assertEqual(self.state()["tasks"]["t1"]["createdAt"], at_(0))
        steps = [(("revise", "t1", "--title", "changed"), {"session": s1}),
                 (("comment", "t1", "an agent's words"), {"session": s1}),
                 (("comment", "t1", "the human's words"), {}),
                 (("done", "t1@2", "--note", "n"), {}),
                 (("reopen", "t1", "--comment", "still asks"), {"session": s1}),
                 (("decline", "t1@3", "--reason", "r"), {}),
                 (("reopen", "t1@3", "--reason", "back"), {})]
        for n, (argv, kw) in enumerate(steps, 1):
            with self.subTest(argv=argv):
                self.ok_at(n, *argv, **kw)
                self.assertEqual(self.updated_at(), at_(n))
        self.ok_at(20, "assign", "--class", "needed", "--title", "second", session=s1)
        self.ok_at(21, "withdraw", "t2", "--reason", "not needed", session=s1)
        self.assertEqual(self.updated_at("t2"), at_(21), "a withdrawal")

    def test_a_seen_a_shown_and_a_successors_pair_leave_it_as_it_was(self):
        s1 = sid()
        self.ok_at(0, "assign", "--class", "blocking", "--title", TITLE, session=s1)
        self.ok_at(1, "comment", "t1", "which account?")
        before = self.updated_at()
        self.assertEqual(before, at_(1))
        self.ok_at(2, "show", "t1")                              # the human's text show: a seen
        self.ok_at(3, "act", stdin=self.line(act="seen", task="t1", seq=self.state()["seq"]) + "\n")
        self.ok_at(4, "shown", "--session", s1, "--keys", "t1.1")
        self.assertIsNotNone(self.state()["tasks"]["t1"]["outcomes"][0]["shown"], "the shown was marked")
        with mock.patch.object(tasks, "clock", return_value=T0 + 300):
            tasks.cleared(s1, sid())
        self.assertTrue(self.state()["successors"], "the pair was written")
        self.assertEqual(self.updated_at(), before)

    def test_a_reader_gives_the_latest_time_a_task_carries_one_written_before_this_child_among_them(self):
        s1 = sid()
        self.ok_at(0, "assign", "--class", "blocking", "--title", TITLE, session=s1)
        self.ok_at(1, "assign", "--class", "needed", "--title", "second", session=s1)
        self.ok_at(2, "done", "t2", "--note", "n")
        s = self.state()
        for t in s["tasks"].values():
            del t["updatedAt"]                                   # as a sminos before this child wrote them
        # An older writer's comment after the stored time: the comment's time is the later.
        s["tasks"]["t1"]["updatedAt"] = at_(0)
        s["tasks"]["t1"]["comments"].append({"n": 1, "seq": s["seq"] + 1, "by": {"session": s1, "alias": None,
                                                                               "agent": None},
                                             "at": at_(5), "text": "an older writer's", "outcome": None})
        s["seq"] += 1
        self.write_state(s)
        before = self.raw()
        tasks_ = {t["id"]: t for t in json.loads(self.ok("list", "--all", "--json"))["tasks"]}
        self.assertEqual((tasks_["t1"]["updatedAt"], tasks_["t2"]["updatedAt"]), (at_(5), at_(2)))
        self.assertEqual(json.loads(self.ok("show", "t2", "--json"))["task"]["updatedAt"], at_(2))
        self.assertEqual(self.raw(), before, "a reader moves no time")
        # A store's time later than any the task carries is the reader's (a revise leaves no other).
        s = self.state()
        s["tasks"]["t2"]["updatedAt"] = at_(9)
        self.write_state(s)
        self.assertEqual(json.loads(self.ok("show", "t2", "--json"))["task"]["updatedAt"], at_(9))

    def test_every_reader_says_its_set_and_gives_reopens_and_every_outcomes_form(self):
        for argv in (("list", "--json"), ("list", "--closed", "--json"), ("list", "--all", "--json"),
                     ("waiting", "--json")):
            with self.subTest(argv=argv, board="empty"):
                out = self.ok(*argv)
                self.assertTrue(out.startswith('{"v":1,"set":12,'), out)
        self.assertFalse(os.path.exists(self.path()), "an empty board's readers make nothing")
        s1 = sid()
        self.assign(s1)
        self.done("t1", "--note", "n")
        s = self.state()
        self.assertEqual(s["tasks"]["t1"]["outcomes"][0]["form"], 2, "the door marks the form its notice takes")
        self.assertNotIn("reopens", s["tasks"]["t1"], "none in the store until the human reopens")
        del s["tasks"]["t1"]["outcomes"][0]["form"]              # an outcome an older door made
        self.write_state(s)
        task = json.loads(self.ok("show", "t1", "--json"))
        self.assertEqual((task["set"], task["task"]["reopens"], task["task"]["outcomes"][0]["form"]), (12, [], 1))
        listed = json.loads(self.ok("list", "--all", "--json"))
        self.assertEqual((listed["set"], listed["tasks"][0]["reopens"], listed["tasks"][0]["outcomes"][0]["form"]),
                         (12, [], 1))
        waiting = json.loads(self.ok("waiting", "--json"))
        self.assertEqual((waiting["set"], waiting["waiting"][0]["form"]), (12, 1))

    def test_show_prints_the_times_and_a_reopen_and_the_withdrawal_it_undid(self):
        s1 = sid()
        self.ok_at(0, "assign", "--class", "blocking", "--title", TITLE, session=s1)
        lines = self.ok("show", "t1", session=s1).splitlines()
        self.assertIn("  created %s" % tasks.local_time(at_(0)), lines, "unchanged since: no changed")
        self.ok_at(1, "withdraw", "t1", "--reason", "no longer needed", session=s1)
        self.ok_at(2, "reopen", "t1", "--reason", "the console still asks for a login")
        self.ok_at(3, "assign", "--class", "needed", "--title", "second", session=s1)
        self.ok_at(4, "done", "t2")
        self.ok_at(5, "reopen", "t2")
        lines = self.ok("show", "t1", session=s1).splitlines()
        self.assertEqual(lines[2], "  created %s, changed %s" % (tasks.local_time(at_(0)), tasks.local_time(at_(2))))
        self.assertEqual([ln.strip() for ln in lines if ln.strip().startswith(("withdrawn", "reopened"))],
                         ['withdrawn  %s  "no longer needed"' % tasks.local_time(at_(1)),
                          'reopened  %s  "the console still asks for a login"' % tasks.local_time(at_(2))])
        lines = self.ok("show", "t2", session=s1).splitlines()
        self.assertEqual([ln.strip() for ln in lines if ln.strip().startswith(("done", "reopened"))],
                         ["done  %s" % tasks.local_time(at_(4)), "reopened  %s" % tasks.local_time(at_(5))],
                         "no reason given: none printed")
        listed = self.ok("list")
        self.assertNotIn("created", listed, "list prints what it printed")


class HumanReopen(Board):
    """W2 to W6: the human's reopen is a line of the door that names a revision and makes no outcome; the command
    line's `reopen` is that line from a terminal that is no session, and the asker's verb inside one."""

    def closed_three(self, s1):
        """t1 done, t2 declined, t3 withdrawn, each at revision 1."""
        for n, cls in ((1, "blocking"), (2, "needed"), (3, "optional")):
            self.assign(s1, cls=cls, title="task %d" % n)
        self.done("t1", "--note", "logged in")
        self.ok("decline", "t2", "--reason", "not mine")
        self.ok("withdraw", "t3", "--reason", "no longer needed", session=s1)

    def reopen(self, tid, revision, text="", key=None, expect=0):
        line = json.dumps({"v": 1, "key": key or str(uuidlib.uuid4()), "act": "reopen", "task": tid,
                           "revision": revision, "text": text})
        code, out, err = self.t("act", stdin=line + "\n")
        self.assertEqual(code, expect, err)
        return line, json.loads(out) if out else None

    def test_a_reopen_of_a_done_a_declined_and_a_withdrawn_task(self):
        s1 = sid()
        self.closed_three(s1)
        for tid in ("t1", "t2", "t3"):
            with self.subTest(task=tid):
                before = self.state()["tasks"][tid]
                updated = json.loads(self.ok("show", tid, "--json"))["task"]["updated"]
                with mock.patch.object(tasks, "clock", return_value=T0):
                    _, v = self.reopen(tid, 1, "why %s" % tid)
                s = self.state()
                after = s["tasks"][tid]
                self.assertEqual(v, {"v": 1, "key": v["key"], "act": "reopen", "verdict": "applied", "task": tid,
                                     "revision": 2, "state": "open"})
                self.assertEqual((after["state"], after["closed"], after["revision"], after["updatedAt"]),
                                 ("open", None, 2, tasks.stamp(T0)))
                self.assertEqual(after["reopens"], [{"seq": s["seq"], "at": tasks.stamp(T0), "text": "why %s" % tid,
                                                     "was": before["closed"]}])
                for f in ("acts", "agentSeq", "seenSeq", "outcomes", "comments"):
                    self.assertEqual(after[f], before[f], f)
                self.assertEqual(s["applied"][v["key"]]["verdict"], v, "kept by its key")
                self.assertEqual(json.loads(self.ok("show", tid, "--json"))["task"]["updated"], updated,
                                 "no Updated for what the human did themself")
        self.assertEqual([t["id"] for t in json.loads(self.ok("list", "--json"))["tasks"]], ["t1", "t2", "t3"])
        v = json.loads(self.ok("done", "t1@2", "--note", "again"))
        self.assertEqual((v["verdict"], v["outcome"]), ("applied", "t1.2"), "judged as any open task's act")

    def test_open_stale_unknown_and_too_many_open_change_nothing_but_the_kept_verdict(self):
        s1 = sid()
        self.closed_three(s1)
        self.reopen("t1", 1)
        self.ok("done", "t1@2")
        cases = [("t2@2", "t2", 2, {"verdict": "stale", "task": "t2", "revision": 1, "state": "declined"}),
                 ("t1 at its first", "t1", 1, {"verdict": "stale", "task": "t1", "revision": 2, "state": "done"}),
                 ("t9", "t9", 1, {"verdict": "unknown", "task": "t9"})]
        self.reopen("t3", 1)
        cases.append(("t3, open", "t3", 2, {"verdict": "open", "task": "t3", "revision": 2, "state": "open"}))
        for why, tid, rev, want in cases:
            with self.subTest(why=why):
                before = self.state()
                line, v = self.reopen(tid, rev)
                self.assertEqual({k: x for k, x in v.items() if k not in ("v", "key", "act")}, want)
                after = self.state()
                self.assertEqual(after["tasks"], before["tasks"], "no task changed")
                self.assertEqual(after["applied"][v["key"]]["verdict"], v)
                self.assertEqual(after["seq"], before["seq"] + 1, "keeping the verdict is one change")
                again = self.raw()
                self.assertEqual(json.loads(self.ok("act", stdin=line + "\n")), v, "the same line again")
                self.assertEqual(self.raw(), again)
                other = json.loads(line)
                other["text"] = "other words"
                code, out, _ = self.t("act", stdin=json.dumps(other) + "\n")
                self.assertEqual((code, json.loads(out)["verdict"], json.loads(out)["reason"]),
                                 (0, "refused", "key-reused"))
                self.assertEqual(self.raw(), again, "key-reused is not kept")
        s = self.state()
        for n in range(4, 503):                                  # with t3, the board's 500 open tasks
            s["tasks"]["t%d" % n] = dict(s["tasks"]["t3"], id="t%d" % n)
        s["nextId"] = 503
        self.write_state(s)
        before = self.state()
        line, v = self.reopen("t2", 1)
        self.assertEqual({k: x for k, x in v.items() if k != "key"},
                         {"v": 1, "act": "reopen", "verdict": "refused", "reason": "too-many-open"})
        after = self.state()
        self.assertEqual((after["tasks"], after["applied"][v["key"]]["verdict"]), (before["tasks"], v),
                         "a refusal of its own, kept by its key")
        self.assertEqual(json.loads(self.ok("act", stdin=line + "\n")), v)

    def test_a_call_that_mixes_a_reopen_with_other_lines_answers_each_in_order(self):
        s1 = sid()
        self.closed_three(s1)
        lines = [{"v": 1, "key": str(uuidlib.uuid4()), "act": "comment", "task": "t1", "text": "late", "wake": None},
                 {"v": 1, "key": str(uuidlib.uuid4()), "act": "reopen", "task": "t1", "revision": 1, "text": ""},
                 {"v": 1, "key": str(uuidlib.uuid4()), "act": "comment", "task": "t1", "text": "now", "wake": None},
                 {"v": 1, "key": str(uuidlib.uuid4()), "act": "reopen", "task": "t1", "revision": 2, "text": ""}]
        out = self.ok("act", stdin="".join(json.dumps(x) + "\n" for x in lines))
        got = [json.loads(x) for x in out.splitlines()]
        self.assertEqual([(v["key"], v["act"], v["verdict"]) for v in got],
                         [(lines[0]["key"], "comment", "closed"), (lines[1]["key"], "reopen", "applied"),
                          (lines[2]["key"], "comment", "applied"), (lines[3]["key"], "reopen", "open")])

    def test_a_reopen_line_out_of_its_schema_refuses_the_whole_call(self):
        s1 = sid()
        self.closed_three(s1)
        good = self.line(act="comment", task="t2", text="x", wake=None)
        before = self.raw()
        for bad in (self.line(act="reopen", task="t1", revision=1, text="", wake=None),
                    self.line(act="reopen", task="t1", text=""),
                    self.line(act="reopen", task="t1", revision=1),
                    self.line(act="reopen", task="t1", revision=0, text=""),
                    self.line(act="reopen", task="t1", revision=1, text="x" * 10001),
                    self.line(act="reopen", task="t1", revision=1, text=None)):
            with self.subTest(bad=bad):
                self.assertEqual(self.t("act", stdin=good + "\n" + bad + "\n")[0], 2)
                self.assertEqual(self.raw(), before)
        self.assertEqual(self.reopen("t1", 1, "x" * 10000)[1]["verdict"], "applied", "10,000 characters are a reason")

    def test_the_command_line_from_a_terminal_and_from_a_session(self):
        s1 = sid()
        self.closed_three(s1)
        key = str(uuidlib.uuid4())
        code, out, err = self.t("reopen", "t1", "--reason", "the old key still works", "--key", key)
        self.assertEqual((code, err), (0, "key %s\n" % key))
        self.assertEqual(json.loads(out), {"v": 1, "key": key, "act": "reopen", "verdict": "applied", "task": "t1",
                                           "revision": 2, "state": "open"})
        self.assertEqual(self.state()["tasks"]["t1"]["reopens"][0]["text"], "the old key still works")
        self.assertEqual(self.t("reopen", "t1", "--reason", "the old key still works", "--key", key)[:2],
                         (code, out), "the same key answers the first verdict")
        code, out, err = self.t("reopen", "t1@2")
        self.assertEqual((code, json.loads(out)["verdict"]), (3, "open"))
        self.assertTrue(err.startswith("key "))
        code, out, _ = self.t("reopen", "t2")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"), "a bare id names revision 1")
        for argv, says in ((("reopen", "t3", "--comment", "c"), "--comment"),
                           (("reopen", "t3", "--key", "K"), "--key"),
                           (("reopen", "t3@x"), "t3@x")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(says, err)
        self.assertEqual(self.state()["tasks"]["t3"]["state"], "withdrawn")
        # Inside a session: the asker's verb, as before.
        for argv, says in ((("reopen", "t3", "--reason", "r", "--comment", "c"), "--reason"),
                           (("reopen", "t3@1", "--comment", "c"), "revision"),
                           (("reopen", "t3", "--comment", "c", "--key", str(uuidlib.uuid4())), "--key"),
                           (("reopen", "t3"), "the following arguments are required: --comment")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv, session=s1)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(says, err)
        self.done("t1@2")
        self.assertEqual(self.ok("reopen", "t1", "--comment", "still asks", session=s1), "t1 reopened: revision 3\n")
        t = self.state()["tasks"]["t1"]
        self.assertEqual((t["state"], len(t["reopens"]), t["comments"][-1]["text"]), ("open", 1, "still asks"),
                         "the asker's reopen is a comment, not entered in reopens")
        code, _, err = self.t("reopen", "t3", "--comment", "c", session=s1)
        self.assertEqual(code, 3, "only a done task is the asker's to reopen")
        self.assertIn("only a done task is reopened", err)

    def test_the_key_is_printed_before_anything_is_applied(self):
        s1 = sid()
        self.closed_three(s1)
        seen = []
        real = tasks.apply_line

        def check(line, memo=None):
            seen.append(sys.stderr.getvalue())
            return real(line, memo)
        with mock.patch.object(tasks, "apply_line", side_effect=check):
            self.t("reopen", "t1")
        self.assertTrue(seen and seen[0].startswith("key "), seen)


if __name__ == "__main__":
    unittest.main(verbosity=1)
