#!/usr/bin/env python3
"""An act pressed while its task's machine could not be reached, at the door hours or days later (the hosted store's
H6, this repository's #723; the design docs/doperpowers/specs/2026-11-27-task-board-design.md, D4). The published
set's fixtures hold each line's shape and each verdict; here is what they cannot say.

- The pressed time: told to a person and to the asker, and nothing kept, ended or ordered by it (a closed task's thirty
  days, an outcome's hold on its session, a sending's minute, when a task last changed); outside a line's digest.
- The deferral a line was drawn over: judged by the machine's date, with no deferral read where a closing came after it.
- `kept`: no lock, nothing written, no file looked for; the door's own refusals; what it says is what the door says.
- An older sminos (the set's version 11, from git) over a store this door wrote, and this door over a store it wrote.

Hermetic: test_tasks.Board (HOME and SMINOS_HOME temporary, fresh for each test).
Run: python3 -B sminos/tests/test_task_press.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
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

from test_tasks import sminos, tasks  # noqa: E402
from test_task_defer import Deferring, clock_at, day, load_schema, sid  # noqa: E402
import sheet_schema  # noqa: E402

HOUR, DAY = 3600, 86400
OLD_SMINOS = "f1bdcf002"    # main where this change was cut: its tasks' module implements the set's version 11


class Pressing(Deferring):
    def pressed(self, act, ago, tid="t1", **f):
        """A line of the human's pressed `ago` seconds before now."""
        fields = {"done": {"revision": 1, "text": "", "wake": None}, "comment": {"text": "words", "wake": None},
                  "dismiss": {"revision": 1, "text": ""}, "reopen": {"revision": 1, "text": ""},
                  "defer": {"revision": 1, "text": "", "until": None, "wake": None}, "undefer": {}}[act]
        return {"v": 1, "key": str(uuidlib.uuid4()), "act": act, "task": tid, **fields, **f,
                "press": {"at": tasks.stamp(time.time() - ago)}}

    def kept(self, *lines, **kw):
        code, out, err = self.t("kept", stdin="".join(json.dumps(x) + "\n" for x in lines), **kw)
        self.assertEqual(code, 0, err)
        return [json.loads(x) for x in out.splitlines()]


class PressedTime(Pressing):
    def test_a_closed_task_is_kept_and_listed_thirty_days_from_its_closing_here(self):
        """A done pressed 29 days ago, applied now: listed, and its key kept, for thirty days from now."""
        self.assign(sid())
        line = self.pressed("done", 29 * DAY)
        first = self.act(line)
        s = self.state()
        s["tasks"]["t1"]["outcomes"][0]["shown"] = {"at": tasks.stamp(time.time()), "session": sid()}
        self.write_state(s)
        with clock_at(time.time() + 29 * DAY):
            self.assertEqual(tasks.hourly(), [])
            self.assertIn("t1", self.listed("--closed"))
            self.assertEqual(self.act(line), first)
        with clock_at(time.time() + 31 * DAY):
            self.assertEqual(tasks.hourly(), [])
            self.assertEqual(self.state()["tasks"], {})

    def test_an_outcome_that_asked_for_a_wake_keeps_its_session_from_the_step(self):
        s1 = sid()
        tid = self.thread(s1)
        self.assign(s1, cls="needed")
        self.act(self.pressed("done", 10 * DAY, wake=True))
        self.assertIn("t1.1", tasks.keeps(tid, 3 * DAY) or "")
        self.assertIsNone(tasks.keeps(tid, 3 * DAY, now=time.time() + 4 * DAY))

    def test_a_sending_is_due_from_the_step(self):
        self.assign(sid())
        with mock.patch.object(tasks, "told_of", return_value="now"), mock.patch.object(tasks, "settle_made"):
            self.act(self.pressed("done", 5 * HOUR))
        o = self.task()["outcomes"][0]
        self.assertEqual(o["send"], {"state": "due", "since": o["at"], "seq": o["seq"]})
        with mock.patch.object(tasks, "send") as send:
            self.assertEqual(tasks.resolve_due(), [])
        send.assert_not_called()

    def test_the_record_keeps_its_order_and_show_says_both_times(self):
        """A comment pressed five hours ago and applied after an agent's: later in the history and the last change,
        its time the pressed one."""
        s1 = sid()
        self.assign(s1)
        self.ok("comment", "t1", "an agent's words", session=s1)
        line = self.pressed("comment", 5 * HOUR)
        self.act(line)
        t = self.read()
        o = t["outcomes"][0]
        self.assertEqual([c["press"] for c in t["comments"]], [None, line["press"]])
        self.assertEqual((o["press"], t["updatedAt"]), (line["press"], o["at"]))
        self.assertGreater(o["at"], line["press"]["at"])
        both = "%s (applied %s)" % (tasks.local_time(line["press"]["at"]), tasks.local_time(o["at"]))
        hist = [x.strip() for x in self.ok("show", "t1", session=s1).splitlines()]
        [agents] = [i for i, x in enumerate(hist) if "an agent's words" in x]
        self.assertEqual(hist[agents + 1], 'commented  %s  "words"' % both)
        self.assertIn("t1.1  commented on t1  %s" % both, self.ok("waiting").splitlines())

    def test_an_act_applied_as_it_is_pressed_reads_as_one_time(self):
        self.assign(sid())
        self.act(self.pressed("comment", 0))
        self.assertNotIn("applied", self.ok("waiting"))

    def test_a_time_ahead_of_the_clock_is_the_steps_own(self):
        self.assign(sid())
        self.act(self.pressed("dismiss", -5 * HOUR))
        c = self.task()["closed"]
        self.assertEqual(c["press"], {"at": c["at"]})
        self.assertNotIn("applied", self.ok("show", "t1"))

    def test_the_notice_is_what_it_was(self):
        """No form of the notice names a time, so none names a press: the asker reads it in the task."""
        plain = {"kind": "done", "text": "ok", "form": 2, "at": tasks.stamp(time.time())}
        self.assertEqual(tasks.notice_text("asker", "t1", dict(plain, press={"at": "2026-11-27T09:00:00.000Z"})),
                         tasks.notice_text("asker", "t1", plain))

    def test_a_press_that_does_not_read_is_none_to_the_readers(self):
        self.assign(sid())
        self.act(self.pressed("defer", HOUR))
        self.act(self.pressed("comment", HOUR))
        self.act(self.pressed("dismiss", HOUR))
        self.act(self.pressed("reopen", HOUR))
        self.act(self.pressed("defer", HOUR, revision=2))
        schema = {n: load_schema(n) for n in ("show", "waiting")}
        for bad in ("x", None, {}, {"at": "2026-02-30T09:00:00.000Z"}, {"at": 5}):
            with self.subTest(bad=bad):
                s = self.state()
                t = s["tasks"]["t1"]
                for x in t["outcomes"] + t["comments"] + t["closings"] + t["reopens"] + [t["deferred"]]:
                    x["press"] = bad
                self.write_state(s)
                shown = json.loads(self.ok("show", "t1", "--json"))
                self.assertEqual({o["press"] for o in shown["task"]["outcomes"]}, {None})
                self.assertNotIn("press", shown["task"]["deferred"])
                # (the closing in a reopen's `was` is given as stored, as its `by` is, and was not damaged here)
                self.assertEqual(sheet_schema.errors(schema["show"], shown), [])
                self.assertEqual(sheet_schema.errors(schema["waiting"], json.loads(self.ok("waiting", "--json"))), [])
                self.ok("show", "t1")


class DrawnOver(Pressing):
    def test_a_press_that_waited_undoes_no_newer_deferral(self):
        """The case the member is for: Move to Open pressed over t1.1 from another Mac while the human deferred the
        task again at this one."""
        self.assign(sid())
        self.defer("t1", "--until", day(2))
        shown = self.read()["deferred"]["outcome"]
        waited = self.pressed("undefer", HOUR, deferral=shown)
        self.defer("t1", "--until", day(9))
        v = self.act(waited)
        self.assertEqual((v["verdict"], v["revision"], v["state"]), ("stale", 1, "open"))
        self.assertEqual(self.read()["deferred"]["until"], day(9))
        self.assertEqual(self.act(self.pressed("undefer", HOUR, deferral="t1.2"))["verdict"], "applied")

    def test_the_day_decides_by_the_machines_date(self):
        """The deferral stands the evening before its day and not in its first second; either way its key names it."""
        self.assign(sid())
        self.defer("t1", "--until", day(1))
        before = self.state()
        self.assertEqual(self.act(self.pressed("defer", 0, deferral=None))["verdict"], "stale")
        self.write_state(before)
        with clock_at(time.time() + DAY):
            self.assertEqual(self.act(self.pressed("defer", 0, deferral=None))["verdict"], "applied")
            self.write_state(before)
            self.assertEqual(self.act(self.pressed("defer", 0, deferral="t1.1"))["verdict"], "applied")
            self.write_state(before)
            for named in (None, "t1.1"):
                self.assertEqual(self.act(self.pressed("undefer", 0, deferral=named))["verdict"], "open")
            self.assertEqual(self.act(self.pressed("undefer", 0, deferral="t1.7"))["verdict"], "stale")

    def test_a_deferral_a_closing_came_after_is_named_by_nothing(self):
        """An older sminos closes a deferred task, and reopens it, leaving the record: that deferral is over, not
        come."""
        self.assign(sid())
        self.defer("t1")
        rec = self.task()["deferred"]
        self.done("t1")
        self.act(self.pressed("reopen", 0))
        s = self.state()
        s["tasks"]["t1"]["deferred"] = rec
        self.write_state(s)
        self.assertEqual(self.act(self.pressed("undefer", 0, deferral="t1.1"))["verdict"], "stale")
        self.assertEqual(self.act(self.pressed("undefer", 0, deferral=None))["verdict"], "open")

    def test_the_other_refusals_come_first(self):
        self.assign(sid())
        self.assertEqual(self.act(self.pressed("undefer", 0, "t9", deferral="t9.1"))["verdict"], "unknown")
        self.done("t1")
        for act in ("defer", "undefer"):
            self.assertEqual(self.act(self.pressed(act, 0, deferral="t1.9"))["verdict"], "closed")

    def test_a_line_that_names_nothing_is_judged_as_it_was(self):
        self.assign(sid())
        self.defer("t1", "--until", day(2))
        self.defer("t1", "--until", day(9))
        self.assertEqual(self.undefer()["verdict"], "applied")


class Kept(Pressing):
    def test_it_says_what_the_door_would_and_the_door_after_it_applies_once(self):
        self.assign(sid())
        missing = self.pressed("comment", HOUR, text="see this", files=[{"id": "a" * 64, "name": "a.png"}])
        done = self.pressed("done", HOUR)
        before = self.raw()
        self.assertEqual([v["verdict"] for v in self.kept(missing, done)], ["not-kept", "not-kept"])
        self.assertEqual(self.raw(), before)
        verdicts = [self.act(missing), self.act(done)]
        self.assertEqual((verdicts[0]["reason"], verdicts[1]["verdict"]), ("file-missing", "applied"))
        self.assertEqual(self.kept(missing, dict(done, press={"at": "2026-11-27T09:00:00.000Z"})), verdicts)
        other = dict(done, text="another")
        before = self.raw()
        self.assertEqual(self.kept(other), [self.act(other)])
        self.assertEqual(self.raw(), before)

    def test_it_waits_for_no_lock_and_resolves_nothing(self):
        self.assign(sid())
        s = self.state()
        s["tasks"]["t1"].update(acts=1, outcomes=[
            {"key": "t1.1", "seq": 1, "kind": "comment", "at": tasks.stamp(time.time() - HOUR), "revision": 1,
             "text": "x", "wake": False, "shown": None, "endedLine": None, "form": 2,
             "send": {"state": "due", "since": tasks.stamp(time.time() - HOUR), "seq": 1}}])
        self.write_state(s)
        before = self.raw()
        with sminos.flocked(tasks.lock_path(), lock_until=time.time() + 1), \
                mock.patch.object(tasks, "send") as send:
            self.assertEqual(self.kept(self.pressed("done", 0))[0]["verdict"], "not-kept")
        send.assert_not_called()
        self.assertEqual(self.raw(), before)

    def test_it_refuses_what_the_door_refuses(self):
        line = json.dumps(self.pressed("done", 0)) + "\n"
        self.assign(sid())
        for argv in ("act", "kept"):
            with self.subTest(verb=argv):
                self.assertEqual(self.t(argv, stdin=line, session=sid())[:2], (3, ""))
                self.assertEqual(self.t(argv, stdin="")[0], 2)
                self.assertEqual(self.t(argv, stdin="{}\n")[0], 2)
        s = self.state()
        s["version"] = tasks.VERSION + 1
        self.write_state(s)
        said = [self.t(argv, stdin=line) for argv in ("act", "kept")]
        self.assertEqual([x[:2] for x in said], [(1, ""), (1, "")])
        self.assertIn("newer than this sminos writes", said[1][2])

    def test_a_damaged_entry_is_read_as_the_door_reads_it(self):
        self.assign(sid())
        line = self.pressed("done", 0)
        self.act(line)
        for entry in ({"digest": tasks.digest(line)}, {"digest": 5, "verdict": {}}):
            s = self.state()
            s["applied"][line["key"]] = entry
            self.write_state(s)
            self.assertEqual(self.kept(line), [self.act(line)])

    def test_help_names_it(self):
        self.assertIn("applying nothing", " ".join(self.ok("kept", "--help").split()))


# ------------------------------------------------------------ an older sminos


def old_sminos(case):
    """OLD_SMINOS's scripts directory, taken from git into a temporary directory; the test skipped where this
    checkout's history does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_SMINOS + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-11 sminos is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_SMINOS)
    out = tempfile.mkdtemp(prefix="sminos-set11-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_SMINOS, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 11 ", f.read(), "the sminos of the set's version 11")
    return os.path.join(out, scripts)


class OlderSminos(Pressing):
    def run_old(self, *argv, stdin="", expect=0):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        got = subprocess.run([sys.executable, "-B", os.path.join(self.old, "sminos.py"), "task", *argv],
                             input=stdin, capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(got.returncode, expect, got.stderr)
        return got.stdout

    def test_each_side_of_the_version_reads_and_writes_the_others_store(self):
        self.old = old_sminos(self)
        self.assign(sid())
        self.assign(sid())
        # An older door applies a press with no time; its answer lost, the line comes again with one, after the update.
        line = self.pressed("done", 29 * DAY)
        plain = {k: v for k, v in line.items() if k != "press"}
        first = json.loads(self.run_old("act", stdin=json.dumps(plain) + "\n"))
        self.assertEqual((first["verdict"], self.kept(line), self.act(line)), ("applied", [first], first))
        self.assertIsNone(self.read()["outcomes"][0]["press"])
        # This door's store: the older readers read it, at the time the board recorded each act, and its step keeps it.
        self.act(self.pressed("defer", 5 * HOUR, "t2", until=day(9), deferral=None))
        self.act(self.pressed("comment", 5 * HOUR, "t2"))
        closed = self.pressed("done", 29 * DAY, "t2", wake=True)
        self.act(closed)
        listed = json.loads(self.run_old("list", "--all", "--json"))
        self.assertEqual(listed["set"], 11)
        t2 = {t["id"]: t for t in listed["tasks"]}["t2"]
        self.assertEqual((t2["state"], t2["updatedAt"]), ("done", self.task("t2")["closed"]["at"]))
        self.run_old("show", "t2")
        self.run_old("waiting", "--json")
        again = {k: v for k, v in closed.items() if k != "press"}
        self.assertEqual(json.loads(self.run_old("act", stdin=json.dumps(again) + "\n")), self.kept(closed)[0])
        records = [x.get("press") for x in self.task("t2")["outcomes"]]
        reopen = {"v": 1, "key": str(uuidlib.uuid4()), "act": "reopen", "task": "t2", "revision": 1, "text": ""}
        self.assertEqual(json.loads(self.run_old("act", stdin=json.dumps(reopen) + "\n"))["verdict"], "applied")
        t = self.read("t2")
        self.assertEqual([o["press"] for o in t["outcomes"]], records)
        self.assertEqual((t["reopens"][0]["was"]["press"], len([r for r in records if r])), (closed["press"], 3))
        # What it does not know it refuses whole.
        before = self.raw()
        self.run_old("act", stdin=json.dumps(self.pressed("comment", 0, "t2")) + "\n", expect=2)
        self.run_old("act", stdin=json.dumps(dict(reopen, act="undefer", deferral=None)) + "\n", expect=2)
        self.run_old("kept", stdin=json.dumps(reopen) + "\n", expect=2)
        self.assertEqual(self.raw(), before)


if __name__ == "__main__":
    unittest.main(verbosity=1)
