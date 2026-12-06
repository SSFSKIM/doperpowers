#!/usr/bin/env python3
"""How a task closes (child B8 of docs/doperpowers/specs/2026-11-27-task-board-design.md, R49 and R50; its execution
document docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md, M4's Proves, §43 to §45).

- A session's done: another session's makes one outcome of kind `done`, marked form 5 and naming the session, told
  by the door's table as the human's done would be, from the session's own process; its own makes none and is kept
  in `closings`; a deferred task's deferral ends; what is the human's (a revision, a key, a wake, files) and a done
  with no note are refused before the store is read.
- Any session's reopen: of a task the human, another session or its asker marked done, or the human dismissed;
  another session's makes an outcome of a comment's kind, no words and no wake, form 6, which its comment names;
  its own makes nothing more than the asker's did; a declined or withdrawn task is refused, and `revise` and
  `withdraw` stay the asker's.
- The door's `dismiss`: done, its closing marked dismissed and kept in `closings`, nobody told; its refusals.
- The readers: `set` 9, `by` on every outcome and waiting row, `closings` on every task, a closing's `by` and
  `dismissed`, each where it reads; `show`'s words and `waiting`'s.
- The fifth and the sixth form, the start line's sentences for other sessions, the ended line.
- An older sminos (the set's version 8, taken from git) over a store this branch wrote.

Hermetic: test_tasks.Board (HOME and SMINOS_HOME temporary, fresh for each test); the sending's own delivery is
test_tasks_telling.py's (SessionClosing), against the test engine.
Run: python3 -B sminos/tests/test_task_closers.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_tasks import Board, sminos, tasks  # noqa: E402
import sheet_schema  # noqa: E402

SET = os.path.join(os.path.dirname(HERE), "types", "tasks")
NOTE, WHY = "logged in with account B", "the console still asks for a login"
PROJECT = "1c0de000-0000-5000-8000-0000000000aa"
TARGET = "5eed0000-0000-4000-8000-0000000000aa"     # the target a table's rows stand in, no caller's


def sid():
    return str(uuidlib.uuid4())


def load_schema(name):
    with open(os.path.join(SET, "schema", name + ".schema.json")) as f:
        return json.load(f)


def closer(session, thread=None, alias=None, project=None):
    return {"thread": thread, "session": session, "alias": alias, "project": project}


@contextlib.contextmanager
def clock_at(t):
    with mock.patch.object(tasks, "clock", return_value=t):
        yield


class Closers(Board):
    def sdone(self, tid, session, *more, note=NOTE, expect=0):
        code, out, err = self.t("done", tid, *(["--note", note] if note is not None else []), *more, session=session)
        self.assertEqual(code, expect, err)
        if expect == 0:
            self.assertEqual(out, "%s done\n" % tid)
        return out, err

    def sreopen(self, tid, session, comment=WHY, expect=0):
        code, out, err = self.t("reopen", tid, "--comment", comment, session=session)
        self.assertEqual(code, expect, err)
        return out, err

    def dismiss(self, tid, *more, expect=0):
        code, out, err = self.t("dismiss", tid, *more)
        self.assertEqual(code, expect, err)
        return json.loads(out) if out else None

    def act(self, line, expect=0):
        code, out, err = self.t("act", stdin=json.dumps(line) + "\n")
        self.assertEqual(code, expect, err)
        return json.loads(out) if out else None

    def dismiss_line(self, tid="t1", revision=1, text="", key=None):
        return {"v": 1, "key": key or str(uuidlib.uuid4()), "act": "dismiss", "task": tid, "revision": revision,
                "text": text}

    def task(self, tid="t1"):
        return self.state()["tasks"][tid]

    def read(self, tid="t1"):
        return json.loads(self.ok("show", tid, "--json"))["task"]

    def listed(self, *more):
        return {t["id"]: t for t in json.loads(self.ok("list", "--json", *more))["tasks"]}

    def notices(self):
        out = []
        for root, _, names in os.walk(sminos.root()):
            for n in names:
                if n.endswith(".jsonl") and os.sep + "log" in root:
                    with open(os.path.join(root, n)) as f:
                        out += [json.loads(x) for x in f if x.strip()]
        return [e for e in out if e.get("notice") == "tasks"]


# ------------------------------------------------------------ a session's done


class SessionDone(Closers):
    def test_another_sessions_done_closes_the_task_and_makes_one_outcome(self):
        s1, s2 = sid(), sid()
        self.assign(s1)
        self.assign(s1, cls="needed")
        self.ok("comment", "t1", "an agent's words", session=s1)
        before = self.task()
        self.sdone("t1", s2)
        s = self.state()
        t = s["tasks"]["t1"]
        [o] = t["outcomes"]
        self.assertEqual(o, {"key": "t1.1", "seq": s["seq"], "kind": "done", "at": o["at"], "revision": 1,
                             "text": NOTE, "wake": True, "shown": None, "send": None, "endedLine": None, "form": 5,
                             "by": closer(s2)})
        self.assertEqual((t["state"], t["closed"]),
                         ("done", {"how": "done", "seq": s["seq"], "at": o["at"], "text": NOTE, "by": closer(s2)}))
        self.assertEqual((t["acts"], t["updatedAt"]), (before["acts"] + 1, o["at"]))
        for f in ("revision", "comments", "agentSeq", "seenSeq"):
            self.assertEqual(t[f], before[f], f)
        self.assertNotIn("closings", t, "a done that was told is read from its outcome")
        self.sdone("t2", s2)
        self.assertIs(self.task("t2")["outcomes"][0]["wake"], False, "a needed task's done asks no wake")

    def test_its_own_done_is_kept_on_the_task_and_tells_nobody(self):
        s1 = sid()
        self.assign(s1)
        before = self.task()
        self.sdone("t1", s1)
        s = self.state()
        t = s["tasks"]["t1"]
        closing = {"how": "done", "seq": s["seq"], "at": t["updatedAt"], "text": NOTE, "by": closer(s1)}
        self.assertEqual((t["state"], t["closed"], t["closings"], t["outcomes"], t["acts"]),
                         ("done", closing, [closing], [], before["acts"]))
        self.assertEqual(self.notices(), [])
        self.assertEqual(self.ok("remind", "--session", s1), "\n", "no start line names it")

    def test_whose_done_is_the_targets_a_successor_and_the_session_a_clear_left(self):
        s1, s2 = sid(), sid()
        self.thread(s1)
        self.assign(s1)
        self.assign(s1)
        self.pair(s1, s2, thread=self.thread(s2, stopped=True))
        self.assertEqual(self.target()["session"], s2)
        self.sdone("t1", s2)
        self.assertEqual(self.task("t1")["outcomes"], [], "the successor's own")
        self.sdone("t2", s1)
        [o] = self.task("t2")["outcomes"]
        self.assertEqual((o["form"], o["by"]["session"]), (5, s1),
                         "the session a /clear left, its successor alive: another session's, the successor told")
        rec = threads_of(self)
        self.assertEqual(o["by"]["thread"], rec[s1], "its thread as asker_of reads it")

    def test_a_deferred_tasks_done_ends_its_deferral(self):
        s1, s2 = sid(), sid()
        self.assign(s1)
        self.assign(s1)
        for tid, who in (("t1", s2), ("t2", s1)):
            with self.subTest(whose="another's" if who == s2 else "its own"):
                self.ok("defer", tid, "--note", "later")
                self.sdone(tid, who)
                self.assertIsNone(self.task(tid)["deferred"])

    def test_what_is_refused_changes_nothing(self):
        s1, s2 = sid(), sid()
        self.assign(s1)
        self.assign(s1)
        self.done("t2")
        before = self.raw()
        for argv, code, says in (
                (("done", "t1"), 2, "a session's done says what was done: --note \"…\""),
                (("done", "t1", "--note", ""), 2, "a session's done says what was done"),
                (("done", "t1@2", "--note", "x"), 2, "a revision, --key, --wake and --attach are the human's"),
                (("done", "t1@1"), 2, "a session's done says what was done"),
                (("done", "t1", "--note", "x", "--key", str(uuidlib.uuid4())), 2, "are the human's"),
                (("done", "t1", "--note", "x", "--wake"), 2, "are the human's"),
                (("done", "t1", "--note", "x", "--no-wake"), 2, "are the human's"),
                (("done", "t1", "--note", "x", "--attach", "shot.png"), 2, "are the human's"),
                (("done", "t1", "--note", "x" * 10001), 2, "longer than 10000"),
                (("done", "t01", "--note", "x"), 2, "no task id"),
                (("done", "t2", "--note", "x"), 3, "t2 is done: only an open task is marked done"),
                (("done", "t9", "--note", "x"), 3, "no task t9 on this machine's board"),
                (("decline", "t1", "--reason", "x"), 3, tasks.IN_SESSION)):
            with self.subTest(argv=argv):
                code_, out, err = self.t(*argv, session=s2)
                self.assertEqual((code_, out), (code, ""), err)
                self.assertIn(says, err)
                self.assertEqual(self.raw(), before, "nothing changed")

    def test_a_refused_done_or_reopen_keeps_the_pair_its_step_bound(self):
        """§43: a refused session's done changes nothing "but a pair the step bound, as every agent's verb"; so does
        a refused reopen. An unbound /clear successor's refusal binds its pair, and a later task resolves to it."""
        for verb, argv, says in (("done", ("done", "t1", "--note", "x"), "t1 is done: only an open task is marked "
                                                                          "done"),
                                 ("reopen", ("reopen", "t2", "--comment", "x"), "t2 is open: only a done task is "
                                                                                "reopened")):
            with self.subTest(verb=verb):
                self.fresh()
                s1, s2 = sid(), sid()
                self.thread(s1)
                self.assign(s1)
                self.assign(s1)
                self.done("t1")
                self.pair(s1, s2)
                t2 = self.thread(s2)
                code, out, err = self.t(*argv, session=s2)
                self.assertEqual((code, out), (3, ""), err)
                self.assertIn(says, err)
                self.assertEqual(self.state()["successors"][s1]["thread"], t2, "the pair the step bound is kept")
                self.assertEqual(self.target("t2")["session"], s2, "the task resolves to the successor")


def threads_of(case):
    """{session: thread id} of the thread records the test wrote."""
    out = {}
    d = sminos.threads_module().store_dir()
    for n in os.listdir(d):
        if n.endswith(".json"):
            with open(os.path.join(d, n)) as f:
                rec = json.load(f)
            out[rec["current"]] = rec["thread"]
    return out


# ------------------------------------------------------------ any session's reopen


class SessionReopen(Closers):
    def closed_four_ways(self, s1, s2):
        """t1 the human marked done, t2 another session (s2), t3 its asker (s1, its own), t4 the human dismissed."""
        for _ in range(4):
            self.assign(s1)
        self.done("t1", "--note", "by hand")
        self.sdone("t2", s2)
        self.sdone("t3", s1)
        self.dismiss("t4", "--note", "already merged")

    def test_any_session_reopens_any_done_task_and_the_closings_stay(self):
        s1, s2, s3 = sid(), sid(), sid()
        self.closed_four_ways(s1, s2)
        for tid in ("t1", "t2", "t3", "t4"):
            with self.subTest(task=tid):
                before = self.task(tid)
                self.assertEqual(self.sreopen(tid, s3)[0], "%s reopened: revision 2\n" % tid)
                s = self.state()
                t = s["tasks"][tid]
                self.assertEqual((t["state"], t["revision"], t["closed"], t.get("closings"), t["agentSeq"]),
                                 ("open", 2, None, before.get("closings"), s["seq"]))
                self.assertEqual(t["comments"][-1]["by"], {"session": s3, "alias": None, "agent": None})

    def test_a_declined_or_withdrawn_task_is_refused_and_revise_and_withdraw_stay_the_askers(self):
        s1, s3 = sid(), sid()
        for _ in range(3):
            self.assign(s1)
        self.ok("decline", "t1", "--reason", "not mine")
        self.ok("withdraw", "t2", session=s1)
        before = self.raw()
        for argv, says in ((("reopen", "t1", "--comment", "c"), "t1 is declined: only a done task is reopened"),
                           (("reopen", "t2", "--comment", "c"), "t2 is withdrawn: only a done task is reopened"),
                           (("revise", "t3", "--title", "x"), "is not this session's to revise"),
                           (("withdraw", "t3"), "is not this session's to withdraw")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv, session=s3)
                self.assertEqual((code, out), (3, ""))
                self.assertIn(says, err)
        code, out, err = self.t("reopen", "t1", "--comment", "c")
        self.assertEqual((code, out, err), (2, "", "sminos: task reopen: --comment is a session's, from inside one; the "
                                                    "human's reopen takes --reason\n"), "from a terminal")
        self.assertEqual(self.raw(), before)

    def test_another_sessions_reopen_makes_one_outcome_its_comment_names(self):
        s1, s2, s3 = sid(), sid(), sid()
        self.closed_four_ways(s1, s2)
        for tid in ("t1", "t2", "t3", "t4"):
            with self.subTest(task=tid):
                before = self.task(tid)
                self.sreopen(tid, s3)
                s = self.state()
                t = s["tasks"][tid]
                o = t["outcomes"][-1]
                self.assertEqual(o, {"key": "%s.%d" % (tid, before["acts"] + 1), "seq": s["seq"], "kind": "comment",
                                     "at": o["at"], "revision": 2, "text": "", "wake": False, "shown": None,
                                     "send": None, "endedLine": None, "form": 6, "by": closer(s3)},
                                 "no words and no wake, a blocking task's among them")
                self.assertEqual(t["outcomes"][:-1], before["outcomes"])
                self.assertEqual((t["acts"], t["comments"][-1]["outcome"], t["comments"][-1]["text"]),
                                 (before["acts"] + 1, o["key"], WHY))
        self.assertNotIn(WHY, json.dumps([o for t in self.state()["tasks"].values() for o in t["outcomes"]]),
                         "the comment's words are on its comment alone")

    def test_its_own_reopen_makes_nothing_more(self):
        s1, s2, s3 = sid(), sid(), sid()
        self.thread(s1)
        self.assign(s1)
        self.assign(s1)
        self.sdone("t1", s2)
        before = self.task("t1")
        self.sreopen("t1", s1)
        t = self.task("t1")
        self.assertEqual((t["outcomes"], t["acts"], t["comments"][-1]["outcome"]),
                         (before["outcomes"], before["acts"], None), "the asker's reopen of another session's done")
        self.pair(s1, s3, thread=self.thread(s3, stopped=True))
        self.done("t2")
        acts = self.task("t2")["acts"]
        self.sreopen("t2", s3)
        self.assertEqual((self.task("t2")["acts"], self.task("t2")["comments"][-1]["outcome"]), (acts, None),
                         "the successor's, its target now")
        self.assertEqual(self.notices(), [])


# ------------------------------------------------------------ the dismissal


class Dismiss(Closers):
    def test_a_dismiss_closes_the_task_and_makes_nothing(self):
        s1 = sid()
        self.assign(s1, cls="needed")
        self.assign(s1, cls="needed")
        self.ok("comment", "t1", "which one?")
        # The comment's sending, left due by a door that died a while ago: the next door call resolves it as ever.
        s = self.state()
        s["tasks"]["t1"]["outcomes"][0]["send"] = {"state": "due", "since": tasks.stamp(time.time() - 120),
                                                   "seq": s["seq"]}
        self.write_state(s)
        before = self.task()
        waiting = [r["key"] for r in json.loads(self.ok("waiting", "--json"))["waiting"]]
        self.assertEqual(self.ok("remind", "--session", s1).splitlines()[1],
                         "Tasks you assigned to the human: 2 open (0 blocking).")
        v = self.dismiss("t1@1", "--note", "already merged")
        self.assertEqual({k: v[k] for k in ("act", "verdict", "task", "revision", "state")},
                         {"act": "dismiss", "verdict": "applied", "task": "t1", "revision": 1, "state": "done"})
        self.assertNotIn("outcome", v)
        self.assertNotIn("told", v)
        s = self.state()
        t = s["tasks"]["t1"]
        closing = {"how": "done", "seq": s["seq"], "at": t["updatedAt"], "text": "already merged", "dismissed": True}
        self.assertEqual((t["state"], t["closed"], t["closings"]), ("done", closing, [closing]))
        for f in ("acts", "comments", "revision", "agentSeq", "seenSeq"):
            self.assertEqual(t[f], before[f], f)
        self.assertEqual([(o["key"], o["kind"], o["text"]) for o in t["outcomes"]], [("t1.1", "comment", "which one?")])
        self.assertEqual(t["outcomes"][0]["send"], {"state": "none", "at": t["outcomes"][0]["send"]["at"],
                                                    "why": "not-addressable"},
                         "the earlier sending resolved as it would have been")
        self.assertEqual(self.notices(), [])
        self.assertEqual([r["key"] for r in json.loads(self.ok("waiting", "--json"))["waiting"]], waiting)
        self.assertEqual(self.ok("remind", "--session", s1),
                         "t1.1\nTasks you assigned to the human: 1 open (0 blocking).\nThe human acted on tasks you "
                         "assigned: commented on t1. Read one: sminos task show t1\n", "nothing of the dismissal")

    def test_a_dismissed_blocking_task_keeps_no_thread_and_a_deferred_one_is_no_longer_deferred(self):
        s1 = sid()
        tid = self.thread(s1)
        self.assign(s1)
        self.assign(s1, cls="needed")
        self.assertIsNotNone(tasks.keeps(tid, 3 * 86400))
        self.dismiss("t1")
        self.assertIsNone(tasks.keeps(tid, 3 * 86400))
        self.ok("defer", "t2", "--note", "later")
        self.dismiss("t2")
        self.assertIsNone(self.task("t2")["deferred"])
        self.assertEqual(self.task("t2")["closings"][-1]["dismissed"], True)

    def test_stale_closed_and_unknown_change_nothing_but_the_kept_verdict(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.ok("revise", "t1", "--title", "changed", session=s1)
        self.done("t2")
        for line, verdict, more in ((self.dismiss_line("t1", 1), "stale", {"revision": 2, "state": "open"}),
                                    (self.dismiss_line("t2", 1), "closed", {"revision": 1, "state": "done"}),
                                    (self.dismiss_line("t9", 1), "unknown", {})):
            with self.subTest(verdict=verdict):
                before = self.state()
                v = self.act(line)
                self.assertEqual(v["verdict"], verdict)
                for k, x in more.items():
                    self.assertEqual(v[k], x)
                after = self.state()
                self.assertEqual(after["tasks"], before["tasks"])
                self.assertEqual(after["seq"], before["seq"] + 1, "the kept verdict, one step")
                self.assertEqual(self.act(line), v, "the same line again: the first verdict")
                self.assertEqual(self.state(), after)
        line = self.dismiss_line("t1", 2, "done already")
        self.assertEqual(self.act(line)["verdict"], "applied")
        self.assertEqual(self.act(dict(line, text="other")), {"v": 1, "key": line["key"], "act": "dismiss",
                                                              "verdict": "refused", "reason": "key-reused"})

    def test_the_humans_reopen_of_a_dismissed_task_keeps_it(self):
        s1 = sid()
        self.assign(s1)
        self.dismiss("t1", "--note", "already merged")
        closings = self.task()["closings"]
        self.ok("reopen", "t1@1")
        t = self.task()
        self.assertEqual((t["reopens"][0]["was"]["dismissed"], t["closings"]), (True, closings))

    def test_the_command_line_and_its_lines_refusals(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        key = str(uuidlib.uuid4())
        code, out, err = self.t("dismiss", "t1@1", "--note", "already merged", "--key", key)
        self.assertEqual((code, err), (0, "key %s\n" % key))
        self.assertEqual(json.loads(out)["verdict"], "applied")
        self.assertEqual(self.t("dismiss", "t1@1", "--note", "already merged", "--key", key)[:2], (code, out))
        code, out, _ = self.t("dismiss", "t1")
        self.assertEqual((code, json.loads(out)["verdict"]), (3, "closed"))
        before = self.raw()
        for argv in (("dismiss", "t2@x"), ("dismiss", "t2", "--wake")):
            with self.subTest(argv=argv):
                code, out, _ = self.t(*argv)
                self.assertEqual((code, out), (2, ""))
        for bad in (dict(self.dismiss_line("t2"), wake=None), dict(self.dismiss_line("t2"),
                                                                   files=[{"id": "a" * 64, "name": "a.png"}]),
                    {k: v for k, v in self.dismiss_line("t2").items() if k != "revision"},
                    dict(self.dismiss_line("t2"), text="\ud800")):
            with self.subTest(line=bad):
                self.assertEqual(self.t("act", stdin=json.dumps(bad) + "\n")[:2], (2, ""))
        code, out, err = self.t("dismiss", "t2", session=s1)
        self.assertEqual((code, out), (3, ""))
        self.assertIn(tasks.IN_SESSION, err)
        self.assertIn('sminos task done <id> --note "what was done"', err, "it names the verb a session has")
        self.assertEqual(self.raw(), before)


# ------------------------------------------------------------ the readers


class Readers(Closers):
    def four(self):
        """t1 another session's done (s2), t2 its own (s1), t3 dismissed, t4 the human's done: (s1, s2)."""
        s1, s2 = sid(), sid()
        for _ in range(4):
            self.assign(s1)
        self.sdone("t1", s2)
        self.sdone("t2", s1)
        self.dismiss("t3", "--note", "already merged")
        self.done("t4")
        return s1, s2

    def test_every_reader_says_its_set_and_gives_by_and_closings_everywhere(self):
        for argv in (("list", "--json"), ("list", "--closed", "--json"), ("list", "--all", "--json"),
                     ("waiting", "--json")):
            with self.subTest(argv=argv, board="empty"):
                self.assertEqual(json.loads(self.ok(*argv))["set"], 11)
        s1, s2 = self.four()
        got = self.listed("--closed")
        self.assertEqual((got["t1"]["closed"]["by"], got["t1"]["outcomes"][0]["by"], got["t1"]["closings"]),
                         (closer(s2), closer(s2), []))
        self.assertEqual(got["t2"]["closings"], [dict(got["t2"]["closed"])])
        self.assertEqual(got["t2"]["closed"]["by"], closer(s1))
        self.assertEqual((got["t3"]["closed"]["dismissed"], got["t3"]["closings"][0]["dismissed"]), (True, True))
        self.assertNotIn("by", got["t3"]["closed"])
        self.assertNotIn("by", got["t4"]["closed"])
        self.assertNotIn("dismissed", got["t4"]["closed"])
        self.assertEqual((got["t4"]["outcomes"][0]["by"], got["t4"]["closings"]), (None, []))
        rows = {r["key"]: r for r in json.loads(self.ok("waiting", "--json"))["waiting"]}
        self.assertEqual((rows["t1.1"]["by"], rows["t4.1"]["by"]), (closer(s2), None))
        self.assertEqual(json.loads(self.ok("show", "t1", "--json"))["set"], 11)
        schema = {n: load_schema(n) for n in ("list", "show", "waiting")}
        for name, out in (("list", self.ok("list", "--all", "--json")), ("show", self.ok("show", "t2", "--json")),
                          ("waiting", self.ok("waiting", "--json"))):
            self.assertEqual(sheet_schema.errors(schema[name], json.loads(out)), [], name)

    def test_a_by_or_an_entry_that_does_not_read_is_the_humans_or_passed_over(self):
        s1, s2 = self.four()
        s = self.state()
        bad_by = dict(closer(s2), thread="not an id")
        s["tasks"]["t1"]["closed"]["by"] = bad_by
        s["tasks"]["t1"]["outcomes"][0]["by"] = bad_by
        s["tasks"]["t4"]["closed"]["dismissed"] = "yes"
        good = s["tasks"]["t2"]["closings"][0]
        s["tasks"]["t2"]["closings"] = [
            dict(good, by={"session": s1}),                                       # a by that does not read
            {"how": "withdrawn", "seq": 3, "at": good["at"], "text": "x"},        # a withdrawal's
            {"how": "done", "seq": 3, "at": good["at"], "text": "x"},             # a done's with neither marker
            dict(good, dismissed=True),                                           # both: a dismissal
            dict(good, seq="3"), "a string",
            dict(good, at="yesterday"),                                           # an at not the store's form
            dict(good, at="2026-02-30T12:00:00.000Z"),                            # a time the calendar has not
            dict(good, at=good["at"][:19] + "Z"),                                 # no milliseconds
            dict(good, text="x" * 10001),                                         # a text past 10,000
            dict(good, text="half \ud800 a pair"),                               # a lone surrogate in the text
            dict(good, at=good["at"][:17] + "61.000Z"),                           # a second past 59
            good]
        # Written as JSON escapes (a lone surrogate is no UTF-8), and read by a session's `show`, which writes no
        # `seen`: the human's would replace the store, and no store holding a lone surrogate anywhere is written.
        with open(tasks.state_path(), "w") as f:
            json.dump(s, f, sort_keys=True, indent=1)
        got = self.listed("--closed")
        self.assertNotIn("by", got["t1"]["closed"])
        self.assertIsNone(got["t1"]["outcomes"][0]["by"])
        self.assertNotIn("dismissed", got["t4"]["closed"])
        self.assertEqual(got["t2"]["closings"], [{"how": "done", "seq": good["seq"], "at": good["at"],
                                                 "text": good["text"], "dismissed": True}, good])
        lines = self.ok("show", "t1", session=s1).splitlines()
        self.assertTrue(lines[1].endswith(", done"), lines[1])
        self.assertIn('  done  %s  "%s"' % (tasks.local_time(s["tasks"]["t1"]["outcomes"][0]["at"]), NOTE), lines,
                      "a done whose by does not read is the human's")
        hist = [x.strip() for x in self.ok("show", "t2", session=s1).splitlines() if x.strip().startswith(("done", "dismissed"))]
        at = tasks.local_time(good["at"])
        self.assertEqual(hist, ['dismissed  %s  "%s"' % (at, NOTE), 'done  %s  by [%s]  "%s"' % (at, s1[:8], NOTE)])
        schema = {n: load_schema(n) for n in ("list", "waiting", "show")}
        self.assertEqual(sheet_schema.errors(schema["list"], json.loads(self.ok("list", "--all", "--json"))), [])
        self.assertEqual(sheet_schema.errors(schema["waiting"], json.loads(self.ok("waiting", "--json"))), [])
        for tid in ("t1", "t2", "t3", "t4"):
            self.assertEqual(sheet_schema.errors(schema["show"], json.loads(self.ok("show", tid, "--json"))), [], tid)

    def test_show_says_who_closed_a_task_and_waiting_says_another_session(self):
        s1, s2 = self.four()
        s3 = sid()
        tw = lambda tid: self.task(tid)["updatedAt"]  # noqa: E731
        second = lambda tid: self.ok("show", tid).splitlines()[1]  # noqa: E731
        self.assertTrue(second("t1").endswith("at revision 1, done by [%s]" % s2[:8]), second("t1"))
        self.assertTrue(second("t2").endswith("at revision 1, done by [%s]" % s1[:8]), second("t2"))
        self.assertTrue(second("t3").endswith("at revision 1, done, dismissed by the human: nobody was told"))
        self.assertTrue(second("t4").endswith("at revision 1, done"), second("t4"))
        closed_at = {tid: tw(tid) for tid in ("t1", "t2", "t3")}
        for tid in ("t1", "t2", "t3"):
            self.sreopen(tid, s3)
        for tid, want in (("t1", 'done  %s  by [%s]  "%s"' % (tasks.local_time(closed_at["t1"]), s2[:8], NOTE)),
                          ("t2", 'done  %s  by [%s]  "%s"' % (tasks.local_time(closed_at["t2"]), s1[:8], NOTE)),
                          ("t3", 'dismissed  %s  "already merged"' % tasks.local_time(closed_at["t3"]))):
            with self.subTest(task=tid):
                lines = [x.strip() for x in self.ok("show", tid).splitlines()]
                self.assertIn(want, lines, "the closing a reopen undid, in the history")
                self.assertTrue(lines[1].endswith("at revision 2, open"), lines[1])
                o = self.task(tid)["outcomes"][-1]
                at = lines.index("reopened  %s  by [%s]" % (tasks.local_time(o["at"]), s3[:8]))
                self.assertFalse([x for x in lines[at + 1:] if x.startswith(("not sent", "a notice", "sending"))],
                                 "its asker has no process and no thread: nothing was to be sent")
                self.assertEqual(lines[at - 1], 'comment  %s  [%s]  "%s"' % (tasks.local_time(o["at"]), s3[:8], WHY),
                                 "its comment the line above it, as any agent's")
        waiting = [x.split("  ")[1] for x in self.ok("waiting").splitlines()]
        self.assertIn("another session marked t1 done", waiting)
        self.assertIn("another session reopened t1", waiting)
        self.assertIn("marked t4 done", waiting)


# ------------------------------------------------------------ telling the target, by the door's table


def standing(state, runner="terminal", project=PROJECT):
    return {"session": TARGET, "thread": None, "project": project, "state": state, "runner": runner,
            "wake": "woken" if state == "stopped" else None, "why": "", "via": "self"}


ROWS = (("running", "terminal", PROJECT), ("stopped", "terminal", PROJECT), ("stopped", "terminal", None),
        ("ended", "terminal", PROJECT), ("gone", "maws", PROJECT), ("gone", "terminal", None))


class Telling(Closers):
    def world(self, target, sent, raises=None):
        """The target standing as `target` for every read, each notice appended to `sent`, the ended line's project
        PROJECT."""
        def notice(session, project, text, live_only):
            if raises is not None:
                raise raises
            sent.append({"session": session, "project": project, "text": text, "liveOnly": live_only})
            return "sent", "sent"
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(tasks, "target_of", side_effect=lambda *a, **k: dict(target)))
        stack.enter_context(mock.patch.object(sminos, "board_notice", side_effect=notice))
        stack.enter_context(mock.patch.object(sminos, "board_notice_event",
                                              side_effect=lambda *a: notice(*a) + (None,)))
        stack.enter_context(mock.patch.object(tasks, "ended_project", return_value=PROJECT))
        return stack

    def test_another_sessions_done_is_told_as_the_humans_done_with_no_wake_choice(self):
        for state, runner, project in ROWS:
            for cls in ("blocking", "needed"):
                with self.subTest(state=state, runner=runner, project=project, cls=cls):
                    self.fresh()
                    s1, s2 = sid(), sid()
                    self.assign(s1, cls=cls)
                    self.assign(s1, cls=cls)
                    human, session = [], []
                    with self.world(standing(state, runner, project), human):
                        self.done("t1", "--note", NOTE)
                    with self.world(standing(state, runner, project), session):
                        self.sdone("t2", s2)
                    a, b = self.task("t1")["outcomes"][0], self.task("t2")["outcomes"][0]
                    strip = lambda o: (o["wake"], (o["send"] or {}).get("state"), (o["send"] or {}).get("liveOnly"),  # noqa: E731
                                       (o["send"] or {}).get("why"), o["endedLine"] is not None)
                    self.assertEqual(strip(b), strip(a))
                    self.assertEqual([dict(n, text=None) for n in session], [dict(n, text=None) for n in human],
                                     "what was written, the notice's text apart")
                    for n in session:
                        self.assertNotIn(NOTE, n["text"])
                    if state == "ended":
                        self.assertEqual([n["text"] for n in session],
                                         ["tasks: t2 was completed; the conversation that assigned it has ended. It is "
                                          "on the board: sminos task show t2"])
                    if state == "running":
                        self.assertEqual(session[0]["text"], "[tasks v5] Another session marked t2 done, a task you "
                                                             "assigned. Its note is in the task: sminos task show t2")
                    if state == "stopped" and project:
                        self.assertEqual([n["liveOnly"] for n in session], [False] if cls == "blocking" else [],
                                         "a stopped target of a blocking task is sent one that may wake")

    def test_a_sending_that_raises_leaves_it_due_for_a_later_call(self):
        s1, s2 = sid(), sid()
        self.assign(s1)
        with self.world(standing("running"), [], raises=RuntimeError("the log is gone")):
            code, out, err = self.t("done", "t1", "--note", NOTE, session=s2)
        self.assertEqual((code, out), (0, "t1 done\n"))
        self.assertEqual(err, "sminos: task: the sending of t1.1 is left as it stands: the log is gone\n")
        self.assertEqual(self.task()["outcomes"][0]["send"]["state"], "due")
        sent = []
        with self.world(standing("running"), sent), clock_at(time.time() + 61):
            self.assertEqual(tasks.resolve_due(), [])
        self.assertEqual((self.task()["outcomes"][0]["send"]["state"], len(sent)), ("sent", 1))

    def test_another_sessions_reopen_is_told_to_a_target_that_runs_and_never_wakes(self):
        want = {("running", "terminal", PROJECT): ("now", True), ("stopped", "terminal", PROJECT): (None, None),
                ("stopped", "terminal", None): (None, None), ("ended", "terminal", PROJECT): ("ended", None),
                ("gone", "maws", PROJECT): (None, None), ("gone", "terminal", None): (None, None)}
        for state, runner, project in ROWS:
            for cls in ("blocking", "needed"):
                with self.subTest(state=state, runner=runner, project=project, cls=cls):
                    self.fresh()
                    s1, s3 = sid(), sid()
                    self.assign(s1, cls=cls)
                    self.done("t1")
                    sent = []
                    with self.world(standing(state, runner, project), sent):
                        self.sreopen("t1", s3)
                    o = self.task()["outcomes"][-1]
                    how, live = want[(state, runner, project)]
                    if how == "now":
                        self.assertEqual(sent, [{"session": TARGET, "project": PROJECT, "liveOnly": True,
                                                 "text": "[tasks v6] Another session reopened t1, a task you "
                                                         "assigned. Its comment is in the task: sminos task show t1"}])
                        self.assertEqual((o["send"]["state"], o["send"]["liveOnly"]), ("sent", True))
                    elif how == "ended":
                        self.assertEqual([n["text"] for n in sent],
                                         ["tasks: t1 was reopened; the conversation that assigned it has ended. It is "
                                          "on the board: sminos task show t1"])
                        self.assertIsNone(o["send"])
                    else:
                        self.assertEqual((sent, o["send"]), ([], None), "nothing sent, nothing started")
                    self.assertIs(o["wake"], False)
                    for n in sent:
                        self.assertNotIn(WHY, n["text"])
                    with self.world(standing(state, runner, project), []):
                        rows = [r for r in json.loads(self.ok("waiting", "--json"))["waiting"] if r["key"] == o["key"]]
                    self.assertFalse([r for r in rows if r["wake"] and r["send"] is None],
                                     "no row the waker acts on")

    def test_a_tell_naming_a_reopens_outcome_passes_it_over(self):
        s1, s3 = sid(), sid()
        self.assign(s1)
        self.done("t1")
        with self.world(standing("gone", "maws"), []):
            self.sreopen("t1", s3)
        sent = []
        with self.world(standing("running", "maws"), sent):
            v = self.act({"v": 1, "key": str(uuidlib.uuid4()), "act": "tell", "task": "t1", "session": TARGET,
                          "keys": ["t1.2"]})
        self.assertEqual((v["verdict"], v["keys"], sent), ("applied", [], []))


# ------------------------------------------------------------ the forms, the start line, the ended line


class Forms(unittest.TestCase):
    CLAUSES = (("asker", None, "a task you assigned"),
               ("successor", None, "a task assigned by the conversation this one replaced at a /clear"),
               ("subagent", "a1b2c3d4e5f60718", "a task your subagent a1b2c3d4e5f60718 assigned"))
    BY = closer("5eed0000-0000-4000-8000-00000000000b", alias="relay-fix", project=PROJECT)

    def test_the_fifth_and_the_sixth_form_for_each_clause_quoting_nothing(self):
        for clause, agent, says in self.CLAUSES:
            with self.subTest(clause=clause):
                done = {"kind": "done", "text": NOTE, "form": 5, "by": self.BY}
                reopen = {"kind": "comment", "text": "", "form": 6, "by": self.BY}
                self.assertEqual(tasks.notice_text(clause, "t7", done, agent),
                                 "[tasks v5] Another session marked t7 done, %s. Its note is in the task: sminos task "
                                 "show t7" % says)
                self.assertEqual(tasks.notice_text(clause, "t7", reopen, agent),
                                 "[tasks v6] Another session reopened t7, %s. Its comment is in the task: sminos task "
                                 "show t7" % says)
                for text in (tasks.notice_text(clause, "t7", done, agent),
                             tasks.notice_text(clause, "t7", dict(reopen, text="words"), agent)):
                    for words in (NOTE, "words", "relay-fix", PROJECT):
                        self.assertNotIn(words, text)

    def test_one_marked_5_or_6_that_does_not_read_is_told_in_the_first_form(self):
        first = "[tasks v1] The human %s, a task you assigned. Read it: sminos task show t7"
        for o, word in (({"kind": "done", "form": 5, "by": None}, "marked t7 done"),
                        ({"kind": "done", "form": 5, "by": dict(self.BY, thread=7)}, "marked t7 done"),
                        ({"kind": "done", "form": 5, "by": {"session": self.BY["session"]}}, "marked t7 done"),
                        ({"kind": "done", "form": 5}, "marked t7 done"),
                        ({"kind": "comment", "form": 5, "by": self.BY}, "commented on t7"),
                        ({"kind": "declined", "form": 5, "by": self.BY}, "declined t7"),
                        ({"kind": "comment", "form": 6, "by": "x"}, "commented on t7"),
                        ({"kind": "done", "form": 6, "by": self.BY}, "marked t7 done")):
            with self.subTest(outcome=o):
                self.assertEqual(tasks.notice_text("asker", "t7", dict(o, text=NOTE)), first % word)

    def test_the_others_forms_are_as_they_were(self):
        self.assertEqual(tasks.notice_text("asker", "t7", {"kind": "done", "text": NOTE, "form": 2, "by": None}),
                         '[tasks v2] The human marked t7 done, a task you assigned: "%s". The task whole: sminos task '
                         'show t7' % NOTE)
        self.assertEqual(tasks.notice_text("asker", "t7", {"kind": "comment", "text": "", "form": 4,
                                                           "deferred": {"until": None}}),
                         "[tasks v4] The human deferred t7 with no date, a task you assigned. It stays open. The task "
                         "whole: sminos task show t7")

    def test_the_start_lines_sentences_for_other_sessions(self):
        count = "Tasks you assigned to the human: 2 open (1 blocking)."
        human = "The human acted on tasks you assigned: declined t9. Read one: sminos task show t9"
        done = "Other sessions marked tasks you assigned done: t7; t12. Read one: sminos task show t7"
        reopened = "Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3"
        named = [("session-done", "t7"), ("declined", "t9"), ("session-reopen", "t3"), ("session-done", "t12")]
        self.assertEqual(tasks.start_line(2, 1, named, 0), "\n".join([count, human, done, reopened]))
        self.assertEqual(tasks.start_line(2, 1, named[:2] + named[3:], 0), "\n".join([count, human, done]))
        self.assertEqual(tasks.start_line(2, 1, [named[0], named[3]], 0), "\n".join([count, done]))
        self.assertEqual(tasks.start_line(0, 0, [named[2]], 0), reopened)
        self.assertEqual(tasks.start_line(2, 1, [("declined", "t9")], 0), "\n".join([count, human]), "as it was")
        more = " (and 1 more: sminos task waiting --mine)"
        got = tasks.start_line(0, 0, [("done", "t%d" % n) for n in range(1, 20)] + [("session-done", "t20")], 1)
        self.assertEqual(got.splitlines()[1], "Other sessions marked tasks you assigned done: t20%s. Read one: sminos "
                                              "task show t20" % more)
        self.assertNotIn("more", got.splitlines()[0])
        got = tasks.start_line(0, 0, [("session-done", "t1"), ("done", "t2")], 4)
        self.assertEqual(got.splitlines(), ["The human acted on tasks you assigned: marked t2 done. Read one: sminos "
                                            "task show t2",
                                            "Other sessions marked tasks you assigned done: t1%s. Read one: sminos "
                                            "task show t1" % " (and 4 more: sminos task waiting --mine)"])

    def test_the_ended_lines_words(self):
        self.assertEqual(tasks.ended_line("session-done", "t7"), tasks.ENDED % ("t7", "completed", "t7"))
        self.assertEqual(tasks.ended_line("session-reopen", "t7"), tasks.ENDED % ("t7", "reopened", "t7"))
        self.assertEqual(tasks.told_kind({"kind": "done", "by": self.BY}), "session-done")
        self.assertEqual(tasks.told_kind({"kind": "comment", "by": self.BY}), "session-reopen")
        self.assertEqual(tasks.told_kind({"kind": "done", "by": None}), "done")
        self.assertEqual(tasks.told_kind({"kind": "declined", "by": self.BY}), "declined")


class StartLine(Closers):
    def test_remind_names_the_humans_acts_other_sessions_dones_and_reopens(self):
        s1, s2, s3 = sid(), sid(), sid()
        for _ in range(4):
            self.assign(s1, cls="needed")
        self.done("t1")
        self.sdone("t2", s2)
        self.done("t3")
        self.ok("shown", "--session", s1, "--keys", "t3.1")
        self.sreopen("t3", s3)
        self.assertEqual(self.ok("remind", "--session", s1),
                         "t1.1 t2.1 t3.2\nTasks you assigned to the human: 2 open (0 blocking).\n"
                         "The human acted on tasks you assigned: marked t1 done. Read one: sminos task show t1\n"
                         "Other sessions marked tasks you assigned done: t2. Read one: sminos task show t2\n"
                         "Other sessions reopened tasks you assigned: t3. Read one: sminos task show t3\n")
        self.ok("shown", "--session", s1, "--keys", "t1.1,t3.2")
        self.assertEqual(self.ok("remind", "--session", s1),
                         "t2.1\nTasks you assigned to the human: 2 open (0 blocking).\n"
                         "Other sessions marked tasks you assigned done: t2. Read one: sminos task show t2\n")


# ------------------------------------------------------------ the verbs' words


class Verbs(Closers):
    def test_each_verb_says_what_it_does(self):
        said = lambda *argv: " ".join(self.ok(*argv).split())  # noqa: E731
        self.assertIn("from a terminal that is no session, the human marks a task done; from a session, that session "
                      "marks it done, saying what was done", said("done", "--help"))
        self.assertIn("a note for the asker; from a session it is required, and says what was done",
                      said("done", "--help"))
        self.assertIn("from a terminal that is no session, the human's: put a closed task back on the board, telling "
                      "nobody; from a session: open a done task again, saying why", said("reopen", "--help"))
        self.assertIn("the human's: close an open task as done and tell nobody, for a task that is done already and "
                      "whose asker knows it", said("dismiss", "--help"))
        code, _, err = self.t()
        self.assertIn("|dismiss|", err)
        usage = sminos.__doc__
        self.assertIn("dismiss", usage)


# ------------------------------------------------------------ an older sminos over this branch's store (E.t)


OLD_SMINOS = "868b637f0"    # M1's merge commit: its tasks' module implements the set's version 8, which is installed


def old_sminos(case):
    """The path of OLD_SMINOS's scripts directory, taken from git into a temporary directory; the test skipped where
    this checkout does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_SMINOS + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-8 sminos is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_SMINOS)
    out = tempfile.mkdtemp(prefix="sminos-set8-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_SMINOS, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 8 ", f.read(), "the sminos of the set's version 8")
    return os.path.join(out, scripts)


OLD_PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import sminos
tasks = sminos.sibling_module("sminos_tasks")
sent = []
tasks.target_of = lambda store, task, memo=None: {"session": sys.argv[2], "thread": None, "project": "p",
                                                  "state": "running", "runner": "terminal", "wake": None,
                                                  "why": "", "via": "self"}
sminos.board_notice = lambda session, project, text, live_only: sent.append([text, live_only]) or ("sent", "sent")
tasks.send("t1", "t1.1")
o = [o for o in tasks.read_state()["tasks"]["t1"]["outcomes"] if o["key"] == "t1.1"][0]
print(json.dumps({"sent": sent, "send": o.get("send")}))
"""


class OlderSminos(Closers):
    def test_a_sminos_of_version_8_reads_every_closing_as_the_humans_and_loses_nothing(self):
        """The version-8 module over a store this branch wrote, with another session's done unshown (t1), another
        session's reopen unshown (t2), a session's own done (t3, t5) and a dismissal (t4, t6): its remind names the
        first as `marked t1 done` and the second as `commented on`; its show prints the reopen's outcome as
        `commented` with no words, and every task; its list --closed --json parses under its own set's schema; its
        resolution of the done's due sending writes the first form. Then its two reopens: the human's of a dismissed
        task keeps `dismissed` in `was`, and the asker's of a dismissed task and of its own done leaves `closings`
        byte for byte, after which this branch's show prints both closings; and its asker's reopen of its own done
        writes what this branch's does."""
        old = old_sminos(self)
        s1, s2, s3 = sid(), sid(), sid()
        for _ in range(6):
            self.assign(s1)
        self.sdone("t1", s2)
        self.done("t2", "--note", "by hand")
        self.ok("shown", "--session", s1, "--keys", "t2.1")
        self.sreopen("t2", s3)
        self.sdone("t3", s1, note="ran the migration")
        self.dismiss("t4", "--note", "already merged")
        self.sdone("t5", s1, note="ran it again")
        self.dismiss("t6", "--note", "merged too")

        def run(*argv, stdin="", session=None):
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
            if session:
                env["CLAUDE_CODE_SESSION_ID"] = session
            got = subprocess.run([sys.executable, "-B", os.path.join(old, "sminos.py"), "task", *argv],
                                 input=stdin.encode(), capture_output=True, env=env, timeout=60)
            return got.returncode, got.stdout.decode(), got.stderr.decode()

        code, out, err = run("remind", "--session", s1, "--source", "startup")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "t1.1 t2.2\nTasks you assigned to the human: 1 open (1 blocking).\nThe human acted on "
                              "tasks you assigned: marked t1 done; commented on t2. Read one: sminos task show t1\n")
        for tid in ("t1", "t2", "t3", "t4", "t5", "t6"):
            code, out, err = run("show", tid, session=s1)
            self.assertEqual(code, 0, err)
            if tid == "t2":
                at = tasks.local_time(self.task("t2")["outcomes"][1]["at"])
                self.assertIn("  commented  %s" % at, out.splitlines(), "the reopen's outcome, with no words")
        code, out, err = run("list", "--closed", "--json")
        self.assertEqual(code, 0, err)
        listed = json.loads(out)
        self.assertEqual(listed["set"], 8)
        schema = subprocess.run(["git", "-C", HERE, "show", "%s:sminos/types/tasks/schema/list.schema.json"
                                 % OLD_SMINOS], capture_output=True, text=True, check=True)
        self.assertEqual(sheet_schema.errors(json.loads(schema.stdout), listed), [],
                         "the version-8 list schema takes it")
        # Its resolution of the done's sending, left due by this branch: the first form, recorded sent.
        s = self.state()
        s["tasks"]["t1"]["outcomes"][0]["send"] = {"state": "due", "since": tasks.stamp(time.time() - 120),
                                                   "seq": s["tasks"]["t1"]["outcomes"][0]["seq"]}
        self.write_state(s)
        probe = subprocess.run([sys.executable, "-B", "-c", OLD_PROBE, old, s1], capture_output=True, text=True,
                               env=dict(os.environ), timeout=60)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        got = json.loads(probe.stdout)
        self.assertEqual(got["sent"], [["[tasks v1] The human marked t1 done, a task you assigned. Read it: sminos "
                                        "task show t1", False]], "the first form: the done is true")
        self.assertEqual(got["send"]["state"], "sent")
        # Its human's reopen of a dismissed task, and its asker's reopens of a dismissed task and of its own done.
        code, out, err = run("reopen", "t4@1")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"), err)
        self.assertIs(self.task("t4")["reopens"][0]["was"]["dismissed"], True)
        kept = {tid: json.dumps(self.task(tid)["closings"]) for tid in ("t3", "t4", "t6")}
        before_t3 = self.state()
        for tid in ("t3", "t6"):
            code, out, err = run("reopen", tid, "--comment", "again", session=s1)
            self.assertEqual(code, 0, err)
        for tid in ("t3", "t4", "t6"):
            self.assertEqual(json.dumps(self.task(tid)["closings"]), kept[tid], tid)
        shown = [x.strip() for x in self.ok("show", "t6", session=s1).splitlines()]
        self.assertIn('dismissed  %s  "merged too"' % tasks.local_time(self.task("t6")["closings"][0]["at"]), shown)
        shown = [x.strip() for x in self.ok("show", "t3", session=s1).splitlines()]
        self.assertIn('done  %s  by [%s]  "ran the migration"' % (tasks.local_time(self.task("t3")["closings"][0]["at"]),
                                                                 s1[:8]), shown)
        # The asker's reopen of its own done: what the version-8 step writes, this branch writes (the time apart).
        old_t3 = self.task("t3")
        self.write_state(before_t3)
        self.sreopen("t3", s1, comment="again")
        new_t3 = self.task("t3")
        for t in (old_t3, new_t3):
            t["comments"][-1]["at"] = t["updatedAt"] = "<the step's time>"
        self.assertEqual(new_t3, old_t3)


if __name__ == "__main__":
    unittest.main(verbosity=1)
