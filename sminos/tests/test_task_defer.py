#!/usr/bin/env python3
"""The human's deferral (child B8 of docs/doperpowers/specs/2026-11-27-task-board-design.md; its execution document
docs/doperpowers/plans/2026-12-04-task-board-b8-defer.md, M1's Proves, §38 to §40).

- The door's `defer`: what it writes and what it leaves; the wake the line's and never the class's; `stale`,
  `closed`, `unknown`, `until-past` and a key twice; a second deferral; the line's own checks.
- The door's `undefer`: what it writes and what it tells (nothing); `open` for a task never deferred and for one
  whose day has come; `closed`.
- What ends a deferral: a done, a decline, a withdrawal, the human's reopen, the asker's reopen.
- A deferral stands by the rule and by nothing stored: the day passing writes nothing; a record an older sminos left
  on a task it closed is passed over; the day's edge in a zone ahead of UTC and one behind.
- The readers: `set` 8, `deferred` on every task, outcome and waiting row; `list`'s and `show`'s text; `waiting`'s
  word; `status`'s counts.
- The command line from a terminal and from a session; the start line and the ended line.
- An older sminos (the set's version 7, taken from git) over a store this door wrote with a deferral.

Hermetic: test_tasks.Board (HOME and SMINOS_HOME temporary, fresh for each test).
Run: python3 -B sminos/tests/test_task_defer.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import calendar
import contextlib
import datetime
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
NOTE = "after the release"


def sid():
    return str(uuidlib.uuid4())


def load_schema(name):
    with open(os.path.join(SET, "schema", name + ".schema.json")) as f:
        return json.load(f)


def day(offset=0):
    """The machine's date moved by `offset` days, as the door reads it now."""
    return (datetime.date.fromisoformat(tasks.today()) + datetime.timedelta(days=offset)).isoformat()


@contextlib.contextmanager
def zone(name):
    """The process's local zone for the block, then the one it had."""
    was = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if was is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = was
        time.tzset()


@contextlib.contextmanager
def clock_at(t):
    with mock.patch.object(tasks, "clock", return_value=t):
        yield


class Deferring(Board):
    def defer(self, tid="t1", *more, expect=0):
        code, out, err = self.t("defer", tid, *more)
        self.assertEqual(code, expect, err)
        return json.loads(out) if out else None

    def undefer(self, tid="t1", expect=0):
        code, out, err = self.t("undefer", tid)
        self.assertEqual(code, expect, err)
        return json.loads(out) if out else None

    def act(self, line, expect=0):
        code, out, err = self.t("act", stdin=json.dumps(line) + "\n")
        self.assertEqual(code, expect, err)
        return json.loads(out) if out else None

    def defer_line(self, tid="t1", revision=1, text="", until=None, wake=None, key=None):
        return {"v": 1, "key": key or str(uuidlib.uuid4()), "act": "defer", "task": tid, "revision": revision,
                "text": text, "until": until, "wake": wake}

    def task(self, tid="t1"):
        return self.state()["tasks"][tid]

    def read(self, tid="t1"):
        return json.loads(self.ok("show", tid, "--json"))["task"]

    def listed(self, *more):
        return {t["id"]: t for t in json.loads(self.ok("list", "--json", *more))["tasks"]}


# ------------------------------------------------------------ the door's defer


class Defer(Deferring):
    def test_a_defer_applied_writes_its_record_and_outcome_and_leaves_the_rest(self):
        s1 = sid()
        self.assign(s1, cls="needed")
        self.ok("comment", "t1", "an agent's words", session=s1)
        before, read_before = self.task(), self.read()
        until = day(7)
        v = self.defer("t1", "--until", until, "--note", NOTE)
        self.assertEqual({k: v[k] for k in ("act", "verdict", "task", "revision", "state", "outcome", "told")},
                         {"act": "defer", "verdict": "applied", "task": "t1", "revision": 1, "state": "open",
                          "outcome": "t1.1", "told": "next-start"})
        s = self.state()
        t = s["tasks"]["t1"]
        for f in ("state", "revision", "closed", "comments", "agentSeq", "seenSeq"):
            self.assertEqual(t[f], before[f], f)
        self.assertEqual(t["acts"], before["acts"] + 1)
        [o] = t["outcomes"]
        self.assertEqual({k: o[k] for k in ("key", "kind", "revision", "text", "wake", "shown", "send", "endedLine",
                                            "form", "deferred")},
                         {"key": "t1.1", "kind": "comment", "revision": 1, "text": NOTE, "wake": False, "shown": None,
                          "send": None, "endedLine": None, "form": 4, "deferred": {"until": until}})
        self.assertEqual(t["deferred"], {"seq": s["seq"], "at": o["at"], "until": until, "text": NOTE,
                                         "outcome": "t1.1"})
        self.assertEqual(o["seq"], s["seq"])
        self.assertEqual(t["updatedAt"], o["at"], "the step's time")
        self.assertEqual(self.read()["updated"], read_before["updated"], "Updated is for what an agent changed")
        self.assertEqual([c for c in t["comments"] if c["by"] == "human"], [], "no comment entry for a deferral")

    def test_the_wake_is_the_lines_never_the_classs(self):
        """A blocking task deferred with no wake asked: the outcome's wake is false (a done's would be true)."""
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.assign(s1)
        self.defer("t1", "--until", day(3))
        self.defer("t2", "--until", day(3), "--wake")
        self.defer("t3", "--until", day(3), "--no-wake")
        self.assertEqual([self.task(t)["outcomes"][0]["wake"] for t in ("t1", "t2", "t3")], [False, True, False])
        for t in ("t1", "t2", "t3"):
            self.assertIsNone(self.task(t)["outcomes"][0]["send"], "a gone asker is sent nothing")

    def test_the_wake_and_the_telling_by_the_table(self):
        """told_of for a defer, each state of the target, the line's wake null and true; a done's and a decline's
        for the same targets are as they were."""
        def target(state, runner="terminal", project="p"):
            return {"session": "s", "thread": "t", "project": project, "state": state, "runner": runner, "wake": None,
                    "why": "", "via": "self"}
        rows = (("running", "terminal", "p"), ("stopped", "terminal", "p"), ("stopped", "terminal", None),
                ("ended", "terminal", "p"), ("gone", "maws", "p"), ("gone", "terminal", None),
                ("unknown", "terminal", "p"))
        want = {  # (state, runner, project, the line's wake) -> told
            ("running", "terminal", "p", None): "now", ("running", "terminal", "p", True): "now",
            ("stopped", "terminal", "p", None): "next-start", ("stopped", "terminal", "p", True): "wake",
            ("stopped", "terminal", None, None): "next-start", ("stopped", "terminal", None, True): "next-start",
            ("ended", "terminal", "p", None): "ended", ("ended", "terminal", "p", True): "ended",
            ("gone", "maws", "p", None): "next-start", ("gone", "maws", "p", True): "maws",
            ("gone", "terminal", None, None): "next-start", ("gone", "terminal", None, True): "next-start",
            ("unknown", "terminal", "p", None): "next-start", ("unknown", "terminal", "p", True): "next-start"}
        for cls in ("blocking", "needed", "optional"):
            for state, runner, project in rows:
                for asked in (None, True):
                    with self.subTest(cls=cls, state=state, runner=runner, project=project, wake=asked):
                        wake = asked is True          # L7: the line's, else false
                        got = tasks.told_of(target(state, runner, project), {"class": cls},
                                            {"act": "defer", "wake": asked}, {"wake": wake})
                        self.assertEqual(got, want[(state, runner, project, asked)])
        # A done's and a decline's, unmoved: a blocking task's default wake wakes a stopped asker.
        self.assertEqual(tasks.told_of(target("stopped"), {"class": "blocking"}, {"act": "done", "wake": None},
                                       {"wake": True}), "wake")
        self.assertEqual(tasks.told_of(target("running"), {"class": "needed"}, {"act": "decline", "wake": None},
                                       {"wake": False}), "next-start")

    def test_stale_closed_unknown_and_until_past_change_nothing_but_the_kept_verdict(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.ok("revise", "t1", "--title", "changed", session=s1)
        self.done("t2")
        for line, verdict, more in (
                (self.defer_line("t1", 1, until=day(2)), "stale", {"revision": 2, "state": "open"}),
                (self.defer_line("t2", 1, until=day(2)), "closed", {"revision": 1, "state": "done"}),
                (self.defer_line("t9", 1, until=day(2)), "unknown", {}),
                (self.defer_line("t1", 2, until=day(0)), "refused", {"reason": "until-past"}),
                (self.defer_line("t1", 2, until=day(-1)), "refused", {"reason": "until-past"})):
            with self.subTest(verdict=verdict, until=line["until"]):
                before = self.state()
                v = self.act(line, expect=0)
                self.assertEqual(v["verdict"], verdict)
                for k, x in more.items():
                    self.assertEqual(v[k], x)
                after = self.state()
                self.assertEqual(after["tasks"], before["tasks"], "no task changed")
                self.assertEqual(after["seq"], before["seq"] + 1, "the kept verdict, one step")
                self.assertEqual(after["applied"][line["key"]]["verdict"], v)
                self.assertEqual(self.act(line), v, "the same line again: the first verdict")
                self.assertEqual(self.state(), after, "and nothing changes")
        line = self.defer_line("t1", 2, until=day(1))
        self.assertEqual(self.act(line)["verdict"], "applied", "the day after the machine's date")
        reused = dict(line, until=day(5))
        self.assertEqual(self.act(reused), {"v": 1, "key": line["key"], "act": "defer", "verdict": "refused",
                                            "reason": "key-reused"})

    def test_a_second_defer_replaces_the_record_and_keeps_the_first_outcome(self):
        s1 = sid()
        self.assign(s1, cls="needed")
        self.defer("t1", "--until", day(3), "--note", "first")
        first = self.task()["outcomes"][0]
        v = self.defer("t1", "--until", day(9), "--note", "second")
        self.assertEqual(v["outcome"], "t1.2")
        t = self.task()
        self.assertEqual(t["outcomes"][0], first, "the first outcome, and what was sent for it, as they were")
        self.assertEqual((t["deferred"]["until"], t["deferred"]["text"], t["deferred"]["outcome"]),
                         (day(9), "second", "t1.2"))
        self.assertEqual(t["outcomes"][1]["deferred"], {"until": day(9)})

    def test_the_lines_own_checks_refuse_the_whole_call(self):
        s1 = sid()
        self.assign(s1)
        before = self.raw()
        good = self.defer_line(until=day(2))
        for why, bad in (("a day the calendar does not have", dict(good, until="2026-02-30")),
                         ("a day written short", dict(good, until="2026-2-3")),
                         ("a time, not a day", dict(good, until="2026-12-10T00:00:00Z")),
                         ("until missing", {k: v for k, v in good.items() if k != "until"}),
                         ("files", dict(good, files=[{"id": "a" * 64, "name": "a.png"}])),
                         ("a wake that is no boolean", dict(good, wake=1)),
                         ("a lone surrogate", dict(good, text="\ud800")),
                         ("text too long", dict(good, text="x" * 10001)),
                         ("an undefer with a revision", {"v": 1, "key": good["key"], "act": "undefer", "task": "t1",
                                                         "revision": 1}),
                         ("an undefer with a text", {"v": 1, "key": good["key"], "act": "undefer", "task": "t1",
                                                     "text": ""})):
            with self.subTest(why=why):
                seen = json.dumps({"v": 1, "key": str(uuidlib.uuid4()), "act": "seen", "task": "t1", "seq": 1})
                code, out, err = self.t("act", stdin=seen + "\n" + json.dumps(bad) + "\n")
                self.assertEqual((code, out), (2, ""), err)
                self.assertEqual(self.raw(), before, "nothing applied, the good line before it neither")

    def test_an_older_door_refuses_a_whole_call_with_a_defer_by_the_lists_rule(self):
        """What makes a door before version 8 refuse the line: an act it does not list (check_line)."""
        with mock.patch.dict(tasks.LINE_FIELDS, {}, clear=False):
            del tasks.LINE_FIELDS["defer"]
            with self.assertRaises(tasks.Refused) as got:
                tasks.check_line(self.defer_line(until=day(2)))
        self.assertEqual(got.exception.code, 2)


# ------------------------------------------------------------ the door's undefer


class Undefer(Deferring):
    def test_an_undefer_clears_the_record_and_tells_nobody(self):
        s1 = sid()
        self.assign(s1)
        self.defer("t1", "--until", day(4), "--note", NOTE)
        t = self.task()
        outcomes = [(o["key"], o.get("send"), o.get("shown"), o.get("retold")) for o in t["outcomes"]]
        waiting = json.loads(self.ok("waiting", "--json"))["waiting"]
        with clock_at(time.time() + 60):
            v = self.undefer()
        self.assertEqual({k: v[k] for k in ("act", "verdict", "task", "revision", "state")},
                         {"act": "undefer", "verdict": "applied", "task": "t1", "revision": 1, "state": "open"})
        self.assertNotIn("outcome", v)
        self.assertNotIn("told", v)
        after = self.task()
        self.assertIsNone(after["deferred"])
        self.assertGreater(tasks.epoch(after["updatedAt"]), tasks.epoch(t["updatedAt"]), "updatedAt moved")
        self.assertEqual([(o["key"], o.get("send"), o.get("shown"), o.get("retold")) for o in after["outcomes"]],
                         outcomes, "no outcome made, none moved")
        for f in ("acts", "agentSeq", "seenSeq", "revision", "state", "comments"):
            self.assertEqual(after[f], t[f], f)
        self.assertEqual(json.loads(self.ok("waiting", "--json"))["waiting"], waiting, "waiting lists what it listed")
        self.assertEqual([e for e in self.project_log() if e.get("notice") == "tasks"], [], "no tasks notice")

    def project_log(self):
        out = []
        for root, _, names in os.walk(sminos.root()):
            for n in names:
                if n.endswith(".jsonl") and os.sep + "log" in root:
                    with open(os.path.join(root, n)) as f:
                        out += [json.loads(x) for x in f if x.strip()]
        return out

    def test_open_for_a_task_never_deferred_and_for_one_whose_day_has_come(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.defer("t2", "--until", day(2))
        for tid, later in (("t1", 0), ("t2", 3 * 86400)):
            with self.subTest(task=tid):
                with clock_at(time.time() + later):
                    before = self.state()
                    v = self.undefer(tid, expect=3)
                    self.assertEqual((v["verdict"], v["revision"], v["state"]), ("open", 1, "open"))
                    after = self.state()
                self.assertEqual(after["tasks"], before["tasks"], "nothing but the kept verdict")
                self.assertEqual(after["seq"], before["seq"] + 1)
        self.assertEqual(self.task("t2")["deferred"]["until"], day(2), "the record whose day came stays stored")

    def test_closed_and_unknown(self):
        s1 = sid()
        self.assign(s1)
        self.defer("t1", "--until", day(2))
        self.done("t1")
        self.assertEqual(self.undefer("t1", expect=3)["verdict"], "closed")
        self.assertEqual(self.undefer("t9", expect=3)["verdict"], "unknown")


# ------------------------------------------------------------ what ends a deferral


class Ends(Deferring):
    def test_a_done_a_decline_a_withdrawal_and_both_reopens_end_it(self):
        s1 = sid()
        for _ in range(4):
            self.assign(s1)
        steps = {
            "a done": lambda: self.done("t1"),
            "a decline": lambda: self.ok("decline", "t2", "--reason", "not mine"),
            "a withdrawal": lambda: self.ok("withdraw", "t3", "--reason", "no longer needed", session=s1),
        }
        for tid, (why, step) in zip(("t1", "t2", "t3"), steps.items()):
            with self.subTest(why=why):
                self.defer(tid, "--until", day(5))
                step()
                self.assertIsNone(self.task(tid)["deferred"])
        # The human's reopen and the asker's reopen of a task deferred again since: each ends it in its own step. A
        # closed task cannot be deferred, so the record is put on it by hand, as an older door that closed it left it.
        for why, reopen in (("the human's reopen", lambda: self.ok("reopen", "t1@1")),
                            ("the asker's reopen", lambda: self.ok("reopen", "t1", "--comment", "still", session=s1))):
            with self.subTest(why=why):
                if self.task()["state"] == "open":
                    self.done("t1@%d" % self.task()["revision"])
                s = self.state()
                s["tasks"]["t1"]["deferred"] = {"seq": s["seq"], "at": tasks.stamp(time.time()), "until": day(5),
                                                "text": "", "outcome": "t1.1"}
                self.write_state(s)
                reopen()
                self.assertIsNone(self.task()["deferred"])

    def test_a_revise_and_a_comment_leave_it(self):
        s1 = sid()
        self.assign(s1)
        self.defer("t1", "--until", day(5), "--note", NOTE)
        rec = self.task()["deferred"]
        self.ok("revise", "t1", "--title", "changed", session=s1)
        self.ok("comment", "t1", "an agent's words", session=s1)
        self.ok("comment", "t1", "the human's words")
        self.assertEqual(self.task()["deferred"], rec)
        self.assertEqual(self.read()["deferred"], rec, "still standing")


# ------------------------------------------------------------ a deferral stands by the rule


class Stands(Deferring):
    def test_the_day_passing_writes_nothing_and_every_reader_sees_it_back(self):
        s1 = sid()
        self.assign(s1)
        self.defer("t1", "--until", day(2))
        self.assertEqual(json.loads(self.ok("status", "--session", s1, "--json"))["open"],
                         {"count": 0, "blocking": 0})
        before = self.raw()
        with clock_at(time.time() + 3 * 86400):
            self.assertIsNone(self.listed()["t1"]["deferred"])
            self.assertIsNone(self.listed("--all")["t1"]["deferred"])
            self.assertIsNone(self.read()["deferred"])
            self.assertEqual(json.loads(self.ok("status", "--session", s1, "--json"))["open"],
                             {"count": 1, "blocking": 1}, "counted again on its day")
            self.assertNotIn("deferred", self.ok("list"))
        self.assertEqual(self.raw(), before, "the store, byte for byte")

    def older_closing(self, s1, closing):
        """t1 deferred; then, as a sminos before version 8 does, a closing that leaves the record; then the human's
        reopen of it. The store's record is left as the deferral wrote it."""
        self.assign(s1)
        self.defer("t1", "--until", day(5))
        rec = self.task()["deferred"]
        with mock.patch.object(tasks, "_ends_deferral", lambda t: None):
            closing()
            self.assertEqual(self.task()["deferred"], rec, "an older writer leaves it")
            self.ok("reopen", "t1@1")
        self.assertEqual(self.task()["deferred"], rec)
        self.assertEqual(self.task()["state"], "open")

    def test_a_record_an_older_sminos_left_on_a_task_it_closed_is_passed_over(self):
        for why, close in (("a done", lambda s1: self.done("t1")),
                           ("a withdrawal", lambda s1: self.ok("withdraw", "t1", session=s1))):
            with self.subTest(why=why):
                self.tearDown()
                self.setUp()
                s1 = sid()
                self.older_closing(s1, lambda: close(s1))
                self.assertIsNone(self.read()["deferred"])
                self.assertIsNone(self.listed()["t1"]["deferred"])
                self.assertEqual(json.loads(self.ok("status", "--session", s1, "--json"))["open"]["count"], 1)
                self.assertEqual(self.undefer(expect=3)["verdict"], "open")

    def test_the_days_edge_in_a_zone_ahead_of_utc_and_one_behind(self):
        """Deferred at the zone's last second before the day; not at its first second."""
        for name in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
            with self.subTest(zone=name), zone(name):
                self.tearDown()
                self.setUp()
                s1 = sid()
                self.assign(s1)
                d = datetime.date(2030, 6, 15)
                midnight = time.mktime((d.year, d.month, d.day, 0, 0, 0, 0, 0, -1))
                with clock_at(midnight - 86400 * 3):
                    self.defer("t1", "--until", d.isoformat())
                with clock_at(midnight - 1):
                    self.assertEqual(tasks.today(), "2030-06-14")
                    self.assertIsNotNone(self.read()["deferred"], "the last second before the day")
                with clock_at(midnight):
                    self.assertEqual(tasks.today(), "2030-06-15")
                    self.assertIsNone(self.read()["deferred"], "the first second of the day")
                    self.assertEqual(self.act(self.defer_line(until=d.isoformat()))["reason"], "until-past")


# ------------------------------------------------------------ the readers and the command line


class Readers(Deferring):
    def test_every_reader_says_set_8_and_gives_deferred_everywhere(self):
        for argv in (("list", "--json"), ("list", "--closed", "--json"), ("list", "--all", "--json"),
                     ("waiting", "--json")):
            with self.subTest(argv=argv, board="empty"):
                self.assertEqual(json.loads(self.ok(*argv))["set"], 8)
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.ok("comment", "t2", "which one?")
        self.defer("t1", "--until", day(3), "--note", NOTE)
        listed = self.listed()
        self.assertEqual(listed["t1"]["deferred"]["until"], day(3))
        self.assertIsNone(listed["t2"]["deferred"])
        self.assertEqual(listed["t1"]["outcomes"][0]["deferred"], {"until": day(3)})
        self.assertEqual(listed["t1"]["outcomes"][0]["kind"], "comment")
        self.assertIsNone(listed["t2"]["outcomes"][0]["deferred"])
        shown = json.loads(self.ok("show", "t1", "--json"))
        self.assertEqual(shown["set"], 8)
        rows = {r["key"]: r for r in json.loads(self.ok("waiting", "--json"))["waiting"]}
        self.assertEqual((rows["t1.1"]["kind"], rows["t1.1"]["deferred"]), ("comment", {"until": day(3)}))
        self.assertIsNone(rows["t2.1"]["deferred"])
        schema = {n: load_schema(n) for n in ("list", "show", "waiting")}
        for name, out in (("list", self.ok("list", "--all", "--json")), ("show", self.ok("show", "t1", "--json")),
                          ("waiting", self.ok("waiting", "--json"))):
            self.assertEqual(sheet_schema.errors(schema[name], json.loads(out)), [], name)

    def test_list_prints_a_deferred_task_last_with_its_cell_and_show_and_waiting_say_so(self):
        s1 = sid()
        self.assign(s1, title="first")
        self.assign(s1, cls="optional", title="second")
        self.assign(s1, cls="needed", title="third")
        self.defer("t1", "--until", day(3), "--note", NOTE)
        self.defer("t3")
        rows = self.ok("list").splitlines()
        self.assertEqual([r.split()[0] for r in rows], ["t2", "t1", "t3"], "the deferred after the others, in the "
                                                                         "board's order among themselves")
        self.assertTrue(rows[1].endswith("deferred until %s" % day(3)), rows[1])
        self.assertTrue(rows[2].endswith("deferred, no date"), rows[2])
        self.assertNotIn("deferred", rows[0])
        lines = self.ok("show", "t1", session=s1).splitlines()
        self.assertEqual(lines[3], "  deferred until %s" % day(3), lines)
        o = self.task()["outcomes"][0]
        self.assertIn('  deferred  %s  until %s  "%s"' % (tasks.local_time(o["at"]), day(3), NOTE), lines)
        hist = [x for x in self.ok("show", "t3", session=s1).splitlines() if x.strip().startswith("deferred ")]
        self.assertEqual(hist, ["  deferred  %s  no date" % tasks.local_time(self.task("t3")["outcomes"][0]["at"])])
        self.assertIn("  deferred, no date", self.ok("show", "t3", session=s1).splitlines())
        waiting = self.ok("waiting").splitlines()
        self.assertTrue(any(x.startswith("t1.1  deferred t1  ") for x in waiting), waiting)

    def test_status_counts_no_deferred_task_and_mine_keeps_it(self):
        s1 = sid()
        self.assign(s1, title="first")
        self.assign(s1, cls="needed")
        self.defer("t1", "--until", day(2))
        got = json.loads(self.ok("status", "--session", s1, "--json"))
        self.assertEqual(got["open"], {"count": 1, "blocking": 0})
        self.assertEqual([m["id"] for m in got["mine"]], ["t1"], "the mod has it as notified already")
        self.undefer()
        self.assertEqual(json.loads(self.ok("status", "--session", s1, "--json"))["open"], {"count": 2, "blocking": 1})

    def test_the_command_line_from_a_terminal_and_from_a_session(self):
        s1 = sid()
        self.assign(s1)
        key = str(uuidlib.uuid4())
        code, out, err = self.t("defer", "t1@1", "--until", day(2), "--note", NOTE, "--key", key)
        self.assertEqual((code, err), (0, "key %s\n" % key))
        self.assertEqual(json.loads(out)["verdict"], "applied")
        self.assertEqual(self.t("defer", "t1@1", "--until", day(2), "--note", NOTE, "--key", key)[:2], (code, out),
                         "the same key answers the first verdict")
        code, out, err = self.t("undefer", "t1")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"))
        self.assertTrue(err.startswith("key "))
        code, out, _ = self.t("undefer", "t1")
        self.assertEqual((code, json.loads(out)["verdict"]), (3, "open"))
        v = self.defer("t1")
        self.assertIsNone(self.task()["deferred"]["until"], "no --until is no date")
        self.assertEqual(v["verdict"], "applied")
        before = self.raw()
        for argv, says in ((("defer", "t1", "--until", "2026-02-30"), "no date"),
                           (("defer", "t1", "--until", "soon"), "no date"),
                           (("defer", "t1@x"), "t1@x"),
                           (("undefer", "t01"), "t01")):
            with self.subTest(argv=argv):
                code, out, err = self.t(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(says, err)
        self.assertEqual(self.raw(), before, "nothing applied")
        for argv in (("defer", "t1", "--until", day(2)), ("undefer", "t1")):
            with self.subTest(argv=argv, session=True):
                code, out, err = self.t(*argv, session=s1)
                self.assertEqual((code, out), (3, ""))
                self.assertIn("an agent's session does not complete the human's task", err)
        self.assertEqual(self.raw(), before)
        code, out, _ = self.t("defer", "t1", "--until", "2020-01-01")
        self.assertEqual((code, json.loads(out)["reason"]), (3, "until-past"))

    def test_each_verb_says_what_it_does(self):
        out = self.ok("defer", "--help")
        for words in ("put an open task off, to a day or with no date; it stays open and its asker is told",
                      "the day it returns to the open tasks (YYYY-MM-DD); none: no date"):
            self.assertIn(words, " ".join(out.split()))
        self.assertIn("move a deferred task back among the open ones", " ".join(self.ok("undefer", "--help").split()))
        code, _, err = self.t()
        self.assertIn("defer|undefer", err)


# ------------------------------------------------------------ the start line and the ended line


class Damaged(Deferring):
    def test_a_record_that_does_not_read_is_no_deferral_and_the_readers_keep_their_shape(self):
        s1 = sid()
        self.assign(s1)
        self.defer("t1", "--until", day(3))
        schema = {n: load_schema(n) for n in ("list", "waiting")}
        for why, rec, out in (("no until", {"seq": 1}, {"until": "x"}),
                              ("until alone", {"seq": 100, "until": None}, {"until": "x"}), ("an extra member", None,
                                                                         {"until": day(3), "more": 1}),
                              ("an empty one", None, {})):
            with self.subTest(why=why):
                s = self.state()
                t = s["tasks"]["t1"]
                if rec is not None:
                    t["deferred"] = rec
                t["outcomes"][0]["deferred"] = out
                self.write_state(s)
                listed = json.loads(self.ok("list", "--json"))
                if rec is not None:
                    self.assertIsNone(listed["tasks"][0]["deferred"])
                    self.assertEqual(json.loads(self.ok("status", "--session", s1, "--json"))["open"]["count"], 1)
                want = {"until": day(3)} if "more" in out else None
                self.assertEqual(listed["tasks"][0]["outcomes"][0]["deferred"], want)
                self.assertEqual(sheet_schema.errors(schema["list"], listed), [])
                self.assertEqual(sheet_schema.errors(schema["waiting"], json.loads(self.ok("waiting", "--json"))), [])


class Words(Deferring):
    def test_the_start_line_names_a_deferral_by_its_word_and_no_day(self):
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.done("t1")
        self.defer("t2", "--until", day(3), "--note", NOTE)
        self.assertEqual(self.ok("remind", "--session", s1),
                         "t1.1 t2.1\nTasks you assigned to the human: 1 open (1 blocking).\nThe human acted on tasks "
                         "you assigned: marked t1 done; deferred t2. Read one: sminos task show t1\n",
                         "the deferred task is still counted open")
        self.ok("shown", "--session", s1, "--keys", "t1.1")
        self.assertEqual(self.ok("remind", "--session", s1),
                         "t2.1\nTasks you assigned to the human: 1 open (1 blocking).\nThe human acted on tasks you "
                         "assigned: deferred t2. Read one: sminos task show t2\n", "alone")

    def test_the_ended_line_says_was_deferred(self):
        self.assertEqual(tasks.ended_line("deferred", "t9"), "tasks: t9 was deferred; the conversation that assigned "
                                                             "it has ended. It is on the board: sminos task show t9")
        self.assertEqual(tasks.told_kind({"kind": "comment", "deferred": {"until": None}}), "deferred")
        self.assertEqual(tasks.told_kind({"kind": "comment", "deferred": None}), "comment")
        for kind, how in (("done", "completed"), ("declined", "declined"), ("comment", "commented on")):
            self.assertEqual(tasks.ended_line(kind, "t9"), tasks.ENDED % ("t9", how, "t9"), "as before")


# ------------------------------------------------------------ an older sminos over this door's store (E.f)


OLD_SMINOS = "6bc0a99a3"    # the commit this child's M1 was cut from: its tasks' module implements the set's version 7


def old_sminos(case):
    """The path of OLD_SMINOS's sminos.py, its scripts directory taken from git into a temporary directory, and its
    tasks' module there loaded; the test skipped where this checkout does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_SMINOS + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-7 sminos is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_SMINOS)
    out = tempfile.mkdtemp(prefix="sminos-set7-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_SMINOS, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 7 ", f.read(), "the sminos of the set's version 7")
    return os.path.join(out, scripts)


OLD_PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import sminos
tasks = sminos.sibling_module("sminos_tasks")
state = tasks.read_state()
t = state["tasks"]["t1"]
o = [o for o in t["outcomes"] if o["key"] == "t1.1"][0]
sent = []
if len(sys.argv) > 2:
    # The older resolver over the deferral's due sending: its target running and addressable, its notice caught.
    tasks.target_of = lambda store, task, memo=None: {"session": sys.argv[2], "thread": None, "project": "p",
                                                      "state": "running", "runner": "terminal", "wake": None,
                                                      "why": "", "via": "self"}
    sminos.board_notice = lambda session, project, text, live_only: (sent.append([text, live_only]) or
                                                                     ("sent", "sent"))
    tasks.send("t1", "t1.1")
    o = [o for o in tasks.read_state()["tasks"]["t1"]["outcomes"] if o["key"] == "t1.1"][0]
print(json.dumps({"notice": tasks.notice_text("asker", "t1", o), "ended": tasks.ended_line(o["kind"], "t1"),
                  "sent": sent, "send": o.get("send")}))
"""


class OlderSminos(Deferring):
    def test_a_sminos_of_version_7_reads_a_deferral_as_a_comment_and_fails_nowhere(self):
        """The module of the set's version 7 over a store this door wrote with a deferral whose outcome is unshown:
        its remind names every waiting outcome, the deferral `commented on`; its show prints the task; its
        list --json parses under the version-7 schemas; its composer writes the deferral's notice in the first form;
        its door's done closes the task and leaves `deferred` in the store."""
        old = old_sminos(self)
        s1 = sid()
        self.assign(s1)
        self.assign(s1)
        self.done("t2")
        self.defer("t1", "--until", day(4), "--note", NOTE)
        rec = self.task()["deferred"]

        def run(*argv, stdin="", session=None):
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
            if session:
                env["CLAUDE_CODE_SESSION_ID"] = session
            got = subprocess.run([sys.executable, "-B", os.path.join(old, "sminos.py"), "task", *argv],
                                 input=stdin.encode(), capture_output=True, env=env, timeout=60)
            return got.returncode, got.stdout.decode(), got.stderr.decode()

        code, out, err = run("remind", "--session", s1, "--source", "startup")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "t2.1 t1.1\nTasks you assigned to the human: 1 open (1 blocking).\nThe human acted on "
                              "tasks you assigned: marked t2 done; commented on t1. Read one: sminos task show t2\n")
        code, out, err = run("show", "t1", session=s1)
        self.assertEqual(code, 0, err)
        self.assertIn('commented  ', out)
        self.assertIn('"%s"' % NOTE, out)
        code, out, err = run("list", "--all", "--json")
        self.assertEqual(code, 0, err)
        listed = json.loads(out)
        self.assertEqual(listed["set"], 7)
        old_set = self.set_of(OLD_SMINOS)
        if old_set is not None:
            self.assertEqual(sheet_schema.errors(old_set, listed), [], "the version-7 list schema takes it")
        probe = subprocess.run([sys.executable, "-B", "-c", OLD_PROBE, old], capture_output=True, text=True,
                               env=dict(os.environ), timeout=60)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        said = json.loads(probe.stdout)
        self.assertEqual(said["notice"], "[tasks v1] The human commented on t1, a task you assigned. Read it: sminos "
                                         "task show t1", "the first form: less, never wrong enough to fail")
        self.assertEqual(said["ended"], "tasks: t1 was commented on; the conversation that assigned it has ended. It "
                                        "is on the board: sminos task show t1")
        # Its resolution of the deferral's sending, left due by this door: the first form, for the live alone (the
        # deferral asked no wake), recorded sent over the very due it read.
        s = self.state()
        s["tasks"]["t1"]["outcomes"][0]["send"] = {"state": "due", "since": tasks.stamp(time.time() - 120),
                                                   "seq": s["tasks"]["t1"]["outcomes"][0]["seq"]}
        self.write_state(s)
        probe = subprocess.run([sys.executable, "-B", "-c", OLD_PROBE, old, s1], capture_output=True, text=True,
                               env=dict(os.environ), timeout=60)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        got = json.loads(probe.stdout)
        self.assertEqual(got["sent"], [["[tasks v1] The human commented on t1, a task you assigned. Read it: sminos "
                                        "task show t1", True]])
        self.assertEqual({k: got["send"][k] for k in ("state", "how", "liveOnly")},
                         {"state": "sent", "how": "notice", "liveOnly": True}, "recorded by the older resolver")
        line = {"v": 1, "key": str(uuidlib.uuid4()), "act": "done", "task": "t1", "revision": 1, "text": "",
                "wake": None}
        code, out, err = run("act", stdin=json.dumps(line) + "\n")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "applied"), err)
        t = self.task()
        self.assertEqual((t["state"], t["deferred"]), ("done", rec), "an older door leaves the record")
        self.assertIsNone(self.listed("--all")["t1"]["deferred"], "and this one's readers pass it over")
        sys.stdout.write("\n  older sminos (set 7, %s): remind, show, list --json, notice, a due sending resolved, "
                         "door's done: ran\n"
                         % OLD_SMINOS)

    def set_of(self, commit):
        """The version-7 list schema as that commit published it, or None where git cannot give it."""
        got = subprocess.run(["git", "-C", HERE, "show", "%s:sminos/types/tasks/schema/list.schema.json" % commit],
                             capture_output=True, text=True)
        return json.loads(got.stdout) if got.returncode == 0 else None


if __name__ == "__main__":
    unittest.main(verbosity=1)
