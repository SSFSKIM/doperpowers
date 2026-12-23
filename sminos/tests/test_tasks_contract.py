#!/usr/bin/env python3
"""The Task Board's published set (sminos/types/tasks/) and the commands held to it (the execution document
docs/doperpowers/plans/2026-11-27-task-board-b1.md, M1: gate G1; contracts X1 to X3 and X6).

- The set: the generator (tasks-contract.gen.py --check) reproduces it byte for byte; the manifest is its files';
  every schema keeps to the sheet's keyword subset; every store, line, verdict and reader example validates.
- Every published fixture replays: the command run in-process over its `before/` home with its clock, its
  caller, its standard input (its bytes, from version 7, where `stdinFile` names them) and its directory (`cwd`)
  prints the fixture's output, exits as it says, and leaves its `after/`: the store, and `tasks/files/` by name and
  by byte.
- The readers' --json over every fixture's `after/` validates against the readers' schemas.
- The texts: each example of texts.examples.json is what the module composes from its fields, and each form's
  published pattern reads each notice of its form and nothing else, the other form's among them.
- The lines the schema refuses (examples/invalid.json), each refused whole by the door too.

Run: python3 -B sminos/tests/test_tasks_contract.py   (ends `test_tasks_contract: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "skills", "sminos", "scripts")
SET = os.path.join(PLUGIN, "types", "tasks")
GEN = os.path.join(HERE, "tasks-contract.gen.py")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="tasksc."))
for var in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "SMNS_INTERNAL", "DAEMON_HOME", "AGORA_HOME", "CLAUDE_CONFIG_DIR",
            "SMINOS_RL10", "MAWS_USER_DATA", "SMNS_MEMBER", "MAWS_LANE", "SMINOS_LAUNCH"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), DAEMON_HOST="testhost")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
import sminos  # noqa: E402
import sheet_schema  # noqa: E402 — the validator of the sheet's subset, which this set keeps to
tasks = sminos.sibling_module("sminos_tasks")

CASES = sorted(os.listdir(os.path.join(SET, "fixtures")))
SCHEMAS = ("state", "act-line", "verdict", "list", "show", "waiting", "stage", "kept")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


SCHEMA = {n: load(os.path.join(SET, "schema", n + ".schema.json")) for n in SCHEMAS}


def valid(test, name, instance, where):
    errs = sheet_schema.errors(SCHEMA[name], instance)
    test.assertEqual(errs, [], "%s against %s" % (where, name))


def epoch(ts):
    return tasks.epoch(ts)


class Stdin:
    """Standard input as a command reads it: bytes, and not a terminal."""

    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


class World:
    """A fixture's `world` (README, "Reading the fixtures"): the sessions a process holds, their projects, the
    notices the step sends through sminos, in order, each answered as the fixture says, with the event it names where
    the fixture gives one (version 10), and what sminos's delivery holds of each session it can judge (`delivery`,
    version 10). `left` is what was not sent."""

    def __init__(self, world):
        self.running = set(world["running"])
        self.members = world["members"]
        self.left = list(world["notices"])
        self.delivery = world.get("delivery") or {}
        self.unexpected = []

    def membership(self, session):
        m = self.members.get(session)
        return (m["project"], m["alias"]) if m else (None, None)

    def session_running(self, session):
        return {"sessionId": session, "pid": os.getpid()} if session in self.running else None

    def board_notice_event(self, session, project, text, live_only):
        got = {"session": session, "project": project, "text": text, "liveOnly": live_only}
        want = self.left.pop(0) if self.left else None
        if want is None or {k: want[k] for k in got} != got:
            self.unexpected.append(got)
            return "none", "log-refused", None
        return "sent", want["answer"], want.get("event")

    def board_notice(self, session, project, text, live_only):
        return self.board_notice_event(session, project, text, live_only)[:2]

    def notice_receipts(self, project, session):
        return copy.deepcopy((self.delivery.get(session) or {}).get("receipts") or {})

    def notice_debt(self, project, session, writer, seq, memo=None):
        held = self.delivery.get(session)
        if held is None:
            return None   # a session this machine cannot judge
        if seq <= held["settled"].get(writer, 0) or seq in (held.get("revoked") or {}).get(writer, []):
            return "settled"
        return "owed"

    def patches(self):
        return [mock.patch.object(tasks, "_membership", side_effect=self.membership),
                mock.patch.object(sminos, "session_running", side_effect=self.session_running),
                mock.patch.object(sminos, "board_notice", side_effect=self.board_notice),
                mock.patch.object(sminos, "board_notice_event", side_effect=self.board_notice_event),
                mock.patch.object(sminos, "notice_receipts", side_effect=self.notice_receipts),
                mock.patch.object(sminos, "notice_debt", side_effect=self.notice_debt)]


class Chdir:
    """The command's directory for the replay (a fixture's `cwd`), the test's own again after it."""

    def __init__(self, d):
        self.d, self.was = d, None

    def __enter__(self):
        if self.d is not None:
            self.was = os.getcwd()
            os.chdir(self.d)

    def __exit__(self, *_):
        if self.was is not None:
            os.chdir(self.was)


def replay(home, argv, now, session=None, stdin=None, world=None, cwd=None):
    """One command in this process over the home `home`: (exit, stdout, stderr). `stdin` is text or bytes; `cwd`
    the directory it runs in. The machine's time zone is UTC (README, "Reading the fixtures"): a line that names a
    time says it there."""
    env = {"SMINOS_HOME": home, "HOME": os.path.join(os.path.dirname(home), "h"), "TZ": "UTC"}
    os.makedirs(os.path.join(env["HOME"], ".claude", "sessions"), exist_ok=True)
    out, err = io.StringIO(), io.StringIO()
    data = stdin if isinstance(stdin, bytes) else (stdin or "").encode()
    with contextlib.ExitStack() as stack, mock.patch.dict(os.environ, env), \
            mock.patch.object(tasks, "clock", return_value=now), \
            mock.patch.object(sys, "stdin", Stdin(data)), Chdir(cwd), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        for p in world.patches() if world is not None else ():
            stack.enter_context(p)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        if session:
            os.environ["CLAUDE_CODE_SESSION_ID"] = session
        time.tzset()
        sminos.forget_caches()
        try:
            sminos.main(list(argv))
            code = 0
        except SystemExit as e:
            code = e.code or 0
        finally:
            sminos.forget_caches()
    time.tzset()
    return code, out.getvalue(), err.getvalue()


def home_from(side):
    """A fresh $SMINOS_HOME holding the fixture side's files (an empty one for a side that is not there)."""
    d = tempfile.mkdtemp(dir=BASE)
    home = os.path.join(d, "s")
    if os.path.isdir(side):
        shutil.copytree(side, home)
    else:
        os.makedirs(home)
    os.chmod(home, 0o700)   # as a home sminos made is: no migration speaks up during a replay
    return home


def raw(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def tree(root, sub):
    out = {}
    base = os.path.join(root, sub)
    for d, _, names in os.walk(base):
        for n in names:
            with open(os.path.join(d, n), "rb") as f:
                out[os.path.relpath(os.path.join(d, n), base)] = f.read()
    return out


class TheSet(unittest.TestCase):
    def test_the_generator_reproduces_the_set_byte_for_byte(self):
        got = subprocess.run([sys.executable, "-B", GEN, "--check"], capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)

    def test_the_manifest_is_its_files(self):
        m = load(os.path.join(SET, "MANIFEST.json"))
        have = {}
        for d, _, names in os.walk(SET):
            for n in names:
                p = os.path.relpath(os.path.join(d, n), SET)
                if p != "MANIFEST.json":
                    with open(os.path.join(d, n), "rb") as f:
                        have[p] = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(m["files"], have)
        self.assertEqual((m["v"], m["version"]), (1, 12))
        lines = "".join("%s  %s\n" % (h, p) for p, h in sorted(have.items()))
        self.assertEqual(m["digest"], hashlib.sha256(lines.encode()).hexdigest())

    def test_every_schema_keeps_to_the_subset(self):
        allowed = sheet_schema.KEYWORDS | sheet_schema.ANNOTATIONS

        def walk(node, path):
            if isinstance(node, dict):
                for k, v in node.items():
                    if path.endswith(("properties", "$defs")):
                        walk(v, path + "." + k)
                        continue
                    self.assertIn(k, allowed, "%s.%s" % (path, k))
                    walk(v, path + "." + k)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, "%s[%d]" % (path, i))
        for name, s in SCHEMA.items():
            walk(s, name)

    def test_every_example_validates(self):
        ex = os.path.join(SET, "examples")
        valid(self, "state", load(os.path.join(ex, "state.json")), "examples/state.json")
        for name in ("list", "show", "waiting", "stage"):
            valid(self, name, load(os.path.join(ex, name + ".json")), "examples/%s.json" % name)
        for i, line in enumerate(load(os.path.join(ex, "lines.json"))):
            valid(self, "act-line", line, "examples/lines.json[%d]" % i)
            self.assertEqual(tasks.check_line(dict(line)), line, "the door takes what the schema takes")
        for i, v in enumerate(load(os.path.join(ex, "verdicts.json"))):
            valid(self, "verdict", v, "examples/verdicts.json[%d]" % i)
        for i, v in enumerate(load(os.path.join(ex, "kept.json"))):
            valid(self, "kept", v, "examples/kept.json[%d]" % i)

    def test_the_every_value_store_holds_every_told_and_every_send(self):
        s = load(os.path.join(SET, "examples", "state.json"))
        told = {a["verdict"]["told"] for a in s["applied"].values() if "told" in a["verdict"]}   # a dismiss has none
        self.assertEqual(told, {"now", "wake", "next-start", "ended", "maws"})
        self.assertTrue([o for t in s["tasks"].values() for o in t["outcomes"] if o.get("retold")],
                        "an outcome a tell reopened")
        sends = set()
        for t in s["tasks"].values():
            for o in t["outcomes"]:
                d = o["send"]
                sends.add("null" if d is None else "%s/%s/%s/%s" % (d["state"], d.get("how", ""),
                                                                    d.get("liveOnly", ""), d.get("why", "")))
        self.assertEqual(sends, {"null", "due///", "sent/tell/True/", "sent/notice/True/", "sent/notice/False/",
                                 "none///not-addressable", "none///no-writer", "none///log-refused"})

    def test_each_example_is_one_a_step_can_reach(self):
        """What §3's table guarantees of an outcome, and no more: a send only under `now` or `wake`, none under
        `ended` or `maws`; a notice for the live alone only for an outcome that may not wake, one that may wake only
        for one that may; an ended line only on `ended`; the seqs within the store's. A reader's target, by §2: a
        task with no thread is its asker's session's; a target reached through a /clear's pair (`via: cleared`) has
        a thread to have been followed, and the pair is in the store. Nothing is read back from a target's state
        now into what a sending was allowed to do then."""
        ex = os.path.join(SET, "examples")
        s = load(os.path.join(ex, "state.json"))
        told = {a["verdict"]["outcome"]: a["verdict"]["told"] for a in s["applied"].values()
                if "outcome" in a["verdict"]}
        retold = {k for a in s["applied"].values() if a["verdict"]["act"] == "tell" for k in a["verdict"]["keys"]}
        for t in s["tasks"].values():
            for o in t["outcomes"]:
                with self.subTest(outcome=o["key"]):
                    send = o["send"] or {}
                    self.assertEqual(o.get("retold") is not None, o["key"] in retold, "retold by a kept tell")
                    if o.get("form") in (5, 6):   # a session's step made it (version 9): no line, no kept `told`
                        self.assertTrue(session_made(o), o)
                        if send.get("how") == "notice":
                            self.assertEqual(o["wake"], not send["liveOnly"])
                        continue
                    if o["send"] is not None and o["key"] not in retold:
                        self.assertIn(told[o["key"]], ("now", "wake"))
                    if told[o["key"]] in ("ended", "maws") and o["key"] not in retold:
                        self.assertIsNone(o["send"])
                    if send.get("how") == "notice":
                        self.assertEqual(o["wake"], not send["liveOnly"])
                    if o["endedLine"] is not None:
                        self.assertEqual(told[o["key"]], "ended")
                    self.assertLessEqual(o["seq"], s["seq"])
            with self.subTest(task=t["id"]):
                for f in ("born", "agentSeq", "seenSeq"):
                    self.assertLessEqual(t[f], s["seq"], f)
                self.assertLessEqual((t["closed"] or {}).get("seq", 0), s["seq"], "closed")
        waiting = load(os.path.join(ex, "waiting.json"))
        self.assertEqual(waiting["seq"], s["seq"], "the snapshot is of this store")
        pairs = s["successors"]
        rows = [t for t in load(os.path.join(ex, "list.json"))["tasks"]] + [load(os.path.join(ex, "show.json"))["task"]]
        rows += [dict(s["tasks"][w["task"]], target=w["target"]) for w in load(os.path.join(ex, "waiting.json"))["waiting"]]
        for t in rows:
            first, target = t["askers"][0], t["target"]
            with self.subTest(task=t["id"], target=target["session"]):
                if first["thread"] is None:
                    self.assertEqual((target["session"], target["thread"], target["via"]),
                                     (first["session"], None, "self"))
                if target["via"] == "cleared":
                    self.assertIsNotNone(first["thread"])
                    self.assertTrue([p for p in pairs.values() if p["session"] == target["session"] or
                                     (p["thread"] and p["thread"] == target["thread"])],
                                    "a pair in examples/state.json leads to the target")

    def test_an_id_is_one_rule_in_the_schema_and_the_door(self):
        line = load(os.path.join(SET, "examples", "lines.json"))[0]
        for task_id, ok in (("t1", True), ("t1234567890123", True), ("t0", False), ("t01", False), ("t", False),
                            ("T1", False), ("t1.1", False)):
            with self.subTest(task=task_id):
                this = dict(line, task=task_id)
                self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], this) == [], ok)
                if ok:
                    self.assertEqual(tasks.check_line(dict(this)), this)
                else:
                    with self.assertRaises(tasks.Refused):
                        tasks.check_line(dict(this))
        shown = {"v": 1, "key": line["key"], "act": "shown", "task": "t1", "session": "5eed0000-0000-4000-8000-0000000000a1"}
        for k, ok in (("t1.1", True), ("t12345678901.12345678901", True), ("t1.0", False), ("t1.01", False)):
            with self.subTest(key=k):
                this = dict(shown, keys=[k])
                self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], this) == [], ok)
                if ok:
                    self.assertEqual(tasks.check_line(dict(this)), this)
                else:
                    with self.assertRaises(tasks.Refused):
                        tasks.check_line(dict(this))

    def test_a_reopens_verdict_names_the_state_its_verdict_implies(self):
        """applied and open leave the task open; stale names a task still closed. Each verdict with the other
        state is refused, and the older acts' verdicts are as they were."""
        head = {"v": 1, "key": "5eed0000-0000-4000-8000-00000000c060", "act": "reopen", "task": "t1", "revision": 3}
        for verdict_, good, bad in (("applied", "open", ("done", "declined", "withdrawn")),
                                    ("open", "open", ("done", "declined", "withdrawn")),
                                    ("stale", "done", ("open",))):
            with self.subTest(verdict=verdict_):
                self.assertEqual(sheet_schema.errors(SCHEMA["verdict"], dict(head, verdict=verdict_, state=good)), [])
                for state in bad:
                    self.assertNotEqual(sheet_schema.errors(SCHEMA["verdict"],
                                                            dict(head, verdict=verdict_, state=state)), [], state)
        for state in ("declined", "withdrawn"):
            self.assertEqual(sheet_schema.errors(SCHEMA["verdict"], dict(head, verdict="stale", state=state)), [])
        for act, state in (("done", "open"), ("decline", "open")):
            self.assertEqual(sheet_schema.errors(SCHEMA["verdict"], dict(head, act=act, verdict="stale", state=state)),
                             [], "a done's stale names the open task it was refused on")

    def test_a_defers_and_an_undefers_failures_name_the_states_their_checks_imply(self):
        """Version 8: a defer is stale only on an open task, and either act is closed only on a closed one; version 12:
        so is an undefer, which is stale where it names a deferral that does not stand."""
        head = {"v": 1, "key": "5eed0000-0000-4000-8000-00000000c085", "task": "t1", "revision": 2}
        for act, verdict_, good, bad in (("defer", "stale", ("open",), ("done", "declined", "withdrawn")),
                                         ("undefer", "stale", ("open",), ("done", "declined", "withdrawn")),
                                         ("defer", "closed", ("done", "declined", "withdrawn"), ("open",)),
                                         ("undefer", "closed", ("done", "declined", "withdrawn"), ("open",))):
            for state in good + bad:
                with self.subTest(act=act, verdict=verdict_, state=state):
                    errs = sheet_schema.errors(SCHEMA["verdict"], dict(head, act=act, verdict=verdict_, state=state))
                    self.assertEqual(errs == [], state in good)

    def test_the_schemas_refuse_what_they_must(self):
        line = load(os.path.join(SET, "examples", "lines.json"))[0]
        for bad in (dict(line, extra=1), {k: v for k, v in line.items() if k != "wake"}, dict(line, key="K"),
                    dict(line, task="7"), dict(line, revision=0), dict(line, act="close")):
            with self.subTest(bad=bad):
                self.assertNotEqual(sheet_schema.errors(SCHEMA["act-line"], bad), [])
                with self.assertRaises(tasks.Refused) as got:
                    tasks.check_line(dict(bad))
                self.assertEqual(got.exception.code, 2)
        self.assertNotEqual(sheet_schema.errors(SCHEMA["act-line"], dict(line, act="decline", text="")), [])


def run_case(d, case, home):
    """A fixture's step over `home`: its `cwd` copied for it (a fixture is never written to), its `stdinFile`'s
    bytes as its standard input."""
    cwd = None
    if case.get("cwd") is not None:
        cwd = os.path.join(tempfile.mkdtemp(dir=BASE), "cwd")
        shutil.copytree(os.path.join(d, case["cwd"]), cwd)
    stdin = case["stdin"]
    if case.get("stdinFile") is not None:
        stdin = raw(os.path.join(d, case["stdinFile"]))
    world = World(case["world"]) if case["world"] is not None else None
    return world, replay(home, case["argv"], epoch(case["now"]), case["session"], stdin, world, cwd)


def append(path, data):
    with open(path, "ab") as f:
        f.write(data)


def held_files(home):
    """{name: bytes} under the home's tasks/files/, every entry, a temporary one among them."""
    return tree(home, os.path.join("tasks", "files"))


def session_made(o):
    """An outcome a session's done (form 5, kind done) or reopen (form 6, kind comment, no words, no wake) made,
    its `by` a closer that reads (version 9; B8's §43)."""
    if not tasks.closer_reads(o.get("by")):
        return False
    if o["form"] == 5:
        return o["kind"] == "done"
    return (o["kind"], o["text"], o["wake"]) == ("comment", "", False)


class Fixtures(unittest.TestCase):
    def test_every_fixture_replays(self):
        for name in CASES:
            with self.subTest(case=name):
                d = os.path.join(SET, "fixtures", name)
                case = load(os.path.join(d, "case.json"))
                home = home_from(os.path.join(d, "before"))
                threads_before = tree(home, "threads"), tree(home, "session-records")
                world, (code, out, err) = run_case(d, case, home)
                self.assertEqual((code, out), (case["exit"], case["stdout"]), err)
                self.assertEqual(err, case["stderr"])
                if world is not None:
                    self.assertEqual((world.left, world.unexpected), ([], []), "the notices the world names")
                want = os.path.join(d, "after", "tasks", "state.json")
                got = os.path.join(home, "tasks", "state.json")
                if os.path.exists(want):
                    self.assertEqual(json.dumps(load(got), sort_keys=True, indent=1),
                                     json.dumps(load(want), sort_keys=True, indent=1))
                else:
                    self.assertFalse(os.path.exists(got))
                self.assertEqual((tree(home, "threads"), tree(home, "session-records")), threads_before,
                                 "no step changes a thread record or a session record")
                self.assertEqual(held_files(home), held_files(os.path.join(d, "after")),
                                 "tasks/files/ holds exactly the after's names, each with its bytes")
                left = [n for n in os.listdir(os.path.join(home, "tasks"))] if os.path.isdir(
                    os.path.join(home, "tasks")) else []
                self.assertFalse([n for n in left if n.startswith(".tmp-")])

    def test_every_fixtures_store_and_verdicts_validate(self):
        for name in CASES:
            d = os.path.join(SET, "fixtures", name)
            case = load(os.path.join(d, "case.json"))
            for side in ("before", "after"):
                p = os.path.join(d, side, "tasks", "state.json")
                if os.path.exists(p):
                    valid(self, "state", load(p), "%s/%s" % (name, side))
            if case["argv"][:2] == ["task", "kept"]:
                for i, s in enumerate(case["stdout"].splitlines()):
                    valid(self, "kept", json.loads(s), "%s kept %d" % (name, i))
            if case["argv"][:2] == ["task", "act"]:
                for i, s in enumerate(case["stdin"].splitlines()):
                    valid(self, "act-line", json.loads(s), "%s line %d" % (name, i))
                for i, s in enumerate(case["stdout"].splitlines()):
                    valid(self, "verdict", json.loads(s), "%s verdict %d" % (name, i))
            if case["argv"][:2] == ["task", "stage"]:
                valid(self, "stage", json.loads(case["stdout"]), "%s stage" % name)

    def test_a_fixtures_file_is_its_ids_bytes_and_its_kinds(self):
        """Every copy a fixture's home holds is named by its bytes' SHA-256 and its kind's extension, and every
        record a store names (on a task, a comment or an outcome) has that id, that kind and that size. A linked
        copy (version 11) is named by its bytes' SHA-256 and `.linked`, its kind what linked_kind reads of them, and
        every `links` record has that id, that kind and that size; the fixtures' copies hold both new kinds."""
        ext = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
               "mov": "video/quicktime", "mp4": "video/mp4", "webm": "video/webm"}
        seen = linked = 0
        kinds = set()
        for name in CASES:
            for side in ("before", "after"):
                home = os.path.join(SET, "fixtures", name, side)
                held = held_files(home)
                for n, data in held.items():
                    fid, e = n.split(".")
                    if e == "linked":
                        self.assertEqual(fid, hashlib.sha256(data).hexdigest(), "%s/%s/%s" % (name, side, n))
                        kinds.add(tasks.files.linked_kind(data))
                        continue
                    self.assertEqual((fid, tasks.files.kind_of(data[:64])), (hashlib.sha256(data).hexdigest(),
                                                                             ext[e]), "%s/%s/%s" % (name, side, n))
                p = os.path.join(home, "tasks", "state.json")
                if not os.path.exists(p):
                    continue
                for t in load(p)["tasks"].values():
                    for x in [t] + t["comments"] + t["outcomes"]:
                        for r in x.get("files") or []:
                            seen += 1
                            data = held.get("%s.%s" % (r["id"], tasks.files.EXTENSION[r["kind"]]))
                            self.assertIsNotNone(data, "%s/%s: %s is held" % (name, side, r["id"]))
                            self.assertEqual(r["bytes"], len(data))
                    for x in [t] + t["comments"]:
                        for r in x.get("links") or []:
                            linked += 1
                            data = held.get("%s.linked" % r["id"])
                            self.assertIsNotNone(data, "%s/%s: %s is held" % (name, side, r["id"]))
                            self.assertEqual((r["bytes"], r["kind"]), (len(data), tasks.files.linked_kind(data)))
        self.assertTrue(seen)
        self.assertTrue(linked)
        self.assertLessEqual({"text/plain", "application/octet-stream"}, kinds, "both new kinds among the copies")

    def test_a_replay_is_held_to_its_files(self):
        """The replay compares tasks/files/: a copy missing, one with another name or other bytes, or one more, each
        fails it; and a stage's bytes, which are no UTF-8, arrive as bytes."""
        d = os.path.join(SET, "fixtures", "assign-with-files")
        case = load(os.path.join(d, "case.json"))
        want = held_files(os.path.join(d, "after"))
        self.assertEqual(len(want), 2)
        home = home_from(os.path.join(d, "before"))
        _, (code, out, err) = run_case(d, case, home)
        self.assertEqual((code, held_files(home)), (0, want), err)
        first = sorted(want)[0]
        for why, edit in (("missing", lambda p: os.unlink(p)),
                          ("another name", lambda p: os.rename(p, p + ".x")),
                          ("other bytes", lambda p: append(p, b"!")),
                          ("one more", lambda p: append(os.path.join(os.path.dirname(p), ".tmp-left"), b""))):
            with self.subTest(why=why):
                h = home_from(home)
                edit(os.path.join(h, "tasks", "files", first))
                self.assertNotEqual(held_files(h), want)
        stage = load(os.path.join(SET, "fixtures", "stage", "case.json"))
        data = raw(os.path.join(SET, "fixtures", "stage", stage["stdinFile"]))
        self.assertIsNone(stage["stdin"])
        with self.assertRaises(UnicodeDecodeError):
            data.decode("utf-8")

    def test_each_invalid_line_fails_the_schema_and_the_door_refuses_the_call(self):
        vectors = load(os.path.join(SET, "examples", "invalid.json"))
        self.assertTrue(vectors)
        for v in vectors:
            with self.subTest(why=v["why"]):
                self.assertNotEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(v["line"])), [],
                                    "the schema refuses it")
                home = home_from(os.path.join(SET, v["home"]))
                path = os.path.join(home, "tasks", "state.json")
                before = raw(path)
                good = json.dumps({"v": 1, "key": "5eed0000-0000-4000-8000-00000000cfff", "act": "seen", "task": "t1",
                                   "seq": 1})
                code, out, err = replay(home, ["task", "act"], epoch("2026-11-27T16:30:00.000Z"),
                                        stdin=good + "\n" + v["line"] + "\n")
                self.assertEqual((code, out), (2, ""), err)
                self.assertEqual(raw(path), before, "nothing applied, the good line before it neither")

    def test_each_rejected_line_passes_the_schema_and_the_door_refuses_it(self):
        vectors = load(os.path.join(SET, "examples", "rejected.json"))
        self.assertTrue(vectors)
        for v in vectors:
            with self.subTest(why=v["why"]):
                self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(v["line"])), [],
                                 "the schema takes it")
                home = home_from(os.path.join(SET, v["home"]))
                path = os.path.join(home, "tasks", "state.json")
                before = raw(path)
                code, out, err = replay(home, ["task", "act"], epoch("2026-11-27T16:30:00.000Z"),
                                        stdin=v["line"] + "\n")
                self.assertEqual((code, out), (2, ""), err)
                self.assertEqual(raw(path), before, "nothing applied")

    def test_a_shown_fixture_takes_some_keys_and_passes_over_another_sessions(self):
        """M1's list: a `shown` for a task, some of its keys taken and one passed over as another session's: an
        outcome the store holds, shown to a session other than the line's, beside keys the line marks."""
        found = []
        for name in CASES:
            d = os.path.join(SET, "fixtures", name)
            case = load(os.path.join(d, "case.json"))
            if case["argv"][:2] != ["task", "act"]:
                continue
            before = load(os.path.join(d, "before", "tasks", "state.json"))
            for text, out in zip(case["stdin"].splitlines(), case["stdout"].splitlines()):
                line, verdict = json.loads(text), json.loads(out)
                if line["act"] != "shown" or not verdict.get("keys"):
                    continue
                held = {o["key"]: o for o in before["tasks"][line["task"]]["outcomes"]}
                others = [k for k in line["keys"] if k not in verdict["keys"] and k in held
                          and (held[k]["shown"] or {}).get("session") not in (None, line["session"])]
                if others:
                    found.append(name)
        self.assertTrue(found, "no published shown passes over another session's key")

    def test_every_fixtures_store_is_one_steps_reach(self):
        """Every store a fixture or the examples publish could have been written by the steps: each outcome made by
        a door line kept under its key, or (version 9) by a session's done or reopen, which no line makes: one of
        form 5 or 6 is held to its shape, no applied verdict names it, and where a fixture's own step made it (in
        its `after`, not its `before`), the step is a session's `done` or `reopen` and its `by` that session. Each
        outcome shown to a session that can have been its target (a task with no thread has only its asker's),
        every seq within the store's."""
        stores = [("examples", load(os.path.join(SET, "examples", "state.json")), None, set())]
        for name in CASES:
            d = os.path.join(SET, "fixtures", name)
            case = load(os.path.join(d, "case.json"))
            sides = {}
            for side in ("before", "after"):
                p = os.path.join(d, side, "tasks", "state.json")
                sides[side] = load(p) if os.path.exists(p) else None
            had = {o["key"] for t in (sides["before"] or {"tasks": {}})["tasks"].values() for o in t["outcomes"]}
            for side, st in sides.items():
                if st is not None:
                    stores.append(("%s/%s" % (name, side), st, case if side == "after" else None, had))
        for where, st, case, had in stores:
            made = {a["verdict"].get("outcome") for a in st["applied"].values()
                    if a["verdict"]["verdict"] == "applied"}
            for t in st["tasks"].values():
                for o in t["outcomes"]:
                    with self.subTest(store=where, outcome=o["key"]):
                        if o.get("form") in (5, 6):
                            self.assertTrue(session_made(o), o)
                            self.assertNotIn(o["key"], made, "no line makes a session's outcome")
                            if case is not None and o["key"] not in had:
                                self.assertEqual(case["argv"][:2], ["task", "done" if o["form"] == 5 else "reopen"])
                                self.assertEqual(o["by"]["session"], case["session"])
                        else:
                            self.assertIn(o["key"], made, "an outcome its line made, kept by its key")
                        self.assertLessEqual(o["seq"], st["seq"])
                        if o["shown"] is not None and t["askers"][0]["thread"] is None:
                            self.assertEqual(o["shown"]["session"], t["askers"][0]["session"])

    def test_the_readers_over_every_fixture_validate_and_write_nothing(self):
        for name in CASES:
            d = os.path.join(SET, "fixtures", name)
            case = load(os.path.join(d, "case.json"))
            home = home_from(os.path.join(d, "after"))
            path = os.path.join(home, "tasks", "state.json")
            before = raw(path)
            for argv, schema in ((["task", "list", "--all", "--json"], "list"),
                                 (["task", "waiting", "--json"], "waiting")):
                code, out, err = replay(home, argv, epoch(case["now"]))
                self.assertEqual(code, 0, err)
                valid(self, schema, json.loads(out), "%s %s" % (name, schema))
            state = load(path) if before is not None else {"tasks": {}}
            for tid in state["tasks"]:
                code, out, err = replay(home, ["task", "show", tid, "--json"], epoch(case["now"]))
                self.assertEqual(code, 0, err)
                valid(self, "show", json.loads(out), "%s show %s" % (name, tid))
            self.assertEqual(raw(path), before,
                             "%s: a reader writes nothing" % name)


class Texts(unittest.TestCase):
    EXAMPLES = load(os.path.join(SET, "grammar", "texts.examples.json"))
    NEAR = load(os.path.join(SET, "grammar", "texts.near-misses.json"))

    def test_each_example_is_what_the_module_composes(self):
        for ex in self.EXAMPLES:
            with self.subTest(ex=ex["text"][:60]):
                if ex["form"] == "notice":
                    outcome = {"kind": ex["kind"], "text": ex["words"]}
                    if ex["outcomeForm"] is not None:
                        outcome["form"] = ex["outcomeForm"]
                    if "until" in ex:
                        outcome["deferred"] = {"until": ex["until"]}
                    if "by" in ex:
                        outcome["by"] = ex["by"]
                    if "attached" in ex:
                        outcome["files"] = [{"id": "%064x" % i, "name": "f%d.png" % i, "kind": "image/png",
                                             "bytes": 1} for i in range(ex["attached"])]
                    got = tasks.notice_text(ex["clause"], ex["task"], outcome, ex["agent"])
                elif ex["form"] == "ended":
                    got = tasks.ended_line(ex["kind"], ex["task"])
                elif ex["form"] == "start":
                    got = tasks.start_line(ex["open"], ex["blocking"],
                                           [(o["kind"], o["task"]) for o in ex["outcomes"]], ex["more"])
                else:
                    got = tasks.FORK
                self.assertEqual(got, ex["text"])

    def test_each_forms_published_pattern_reads_its_own_notices_and_no_other_text(self):
        with open(os.path.join(SET, "grammar", "texts.md"), encoding="utf-8") as f:
            lines = [ln.strip() for ln in f]
        for label, form in (("v1", None), ("v2", 2), ("v3", 3), ("v4", 4), ("v5", 5), ("v6", 6)):
            with self.subTest(form=label):
                [pattern] = [ln for ln in lines if ln.startswith("^\\[tasks %s\\]" % label)]
                rx = re.compile(sheet_schema.ecma(pattern))
                mine = [ex for ex in self.EXAMPLES if ex["form"] == "notice" and ex["outcomeForm"] == form]
                self.assertTrue(mine)
                for ex in self.EXAMPLES:
                    self.assertEqual(bool(rx.search(ex["text"])), ex in mine, ex["text"])
                    if ex in mine:
                        self.assertIsNone(rx.search(ex["text"] + "\n"), "a trailing newline is no notice")
                        if form in (2, 5, 6):
                            self.assertEqual(rx.search(ex["text"]).groups(), (ex["task"],), "its one group, the id")
                        if form == 3:
                            self.assertEqual(rx.search(ex["text"]).groups(), (ex["task"], str(ex["attached"])),
                                             "its two groups, the id and how many files")
                        if form == 4:
                            self.assertEqual(rx.search(ex["text"]).groups(), (ex["task"], ex["until"]),
                                             "its two groups, the id and the day (none for no date)")
                for near in self.NEAR:
                    self.assertIsNone(rx.search(near["text"]), near["why"])

    def test_the_third_forms_count_is_the_notices_own_where_the_words_hold_one_too(self):
        with open(os.path.join(SET, "grammar", "texts.md"), encoding="utf-8") as f:
            [pattern] = [ln.strip() for ln in f if ln.strip().startswith("^\\[tasks v3\\]")]
        rx = re.compile(sheet_schema.ecma(pattern))
        records = [{"id": "%064x" % i, "name": "f%d.png" % i, "kind": "image/png", "bytes": 1} for i in range(2)]
        for words in ("They attached 3 files. The task whole: sminos task show t8",
                      "x. They attached 1 file. ", "x. They attached 5 files. " * 300):
            with self.subTest(words=words[:40]):
                text = tasks.notice_text("asker", "t8", {"kind": "done", "text": words, "form": 3, "files": records})
                self.assertEqual(rx.search(text).groups(), ("t8", "2"), text[-120:])

    def test_a_second_or_third_forms_words_read_back_as_the_outcomes_text(self):
        for ex in self.EXAMPLES:
            if ex["form"] != "notice" or ex["outcomeForm"] not in (2, 3, 4) or not ex["words"]:
                continue
            with self.subTest(text=ex["text"][:60]):
                rest = ex["text"].split(": ", 1)[1]
                quoted = (rest.rsplit(". They attached ", 1)[0] if ex["outcomeForm"] == 3 else
                          rest.rsplit(". It stays open. ", 1)[0] if ex["outcomeForm"] == 4 else rest.rsplit(". ", 1)[0])
                words = json.loads(quoted)
                cut = len(ex["words"]) > tasks.NOTICE_WORDS_MAX
                self.assertEqual(words, ex["words"][:tasks.NOTICE_WORDS_MAX - 1] + "…" if cut else ex["words"])
                self.assertEqual(len(words), min(len(ex["words"]), tasks.NOTICE_WORDS_MAX))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    shutil.rmtree(BASE, ignore_errors=True)
    n = result.testsRun - len(result.failures) - len(result.errors)
    print("test_tasks_contract: %d passed" % n)
    sys.exit(0 if result.wasSuccessful() else 1)
