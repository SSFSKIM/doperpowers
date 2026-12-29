#!/usr/bin/env python3
"""A session's cargo from one machine to another (sminos_move_cargo and its parts; the session move spec's D4, D5, D8,
X4), against real git repositories and two folders that stand for the two machines (move_rig.py).

Run: python3 -B sminos/tests/test_move_cargo.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import errno
import json
import os
import random
import resource
import shutil
import socket
import subprocess
import sys
import threading
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from move_rig import OLDER, OP, SESSION, Link, Rig, git, read, snapshot, write  # noqa: E402

import sminos_move_cargo as cargo  # noqa: E402
import sminos_move_landing as landing  # noqa: E402
import sminos_move_parts as parts  # noqa: E402
import sminos_move_wire as wire  # noqa: E402

OP2, OP3 = "1123456789abcdef", "2123456789abcdef"


class Case(unittest.TestCase):
    def setUp(self):
        self.rig = Rig()
        self.addCleanup(self.rig.close)
        self.A, self.B = self.rig.A, self.rig.B

    def ends(self, back):
        return (self.B, self.A) if back else (self.A, self.B)

    def copy(self, op=OP, back=False, **k):
        here, there = self.ends(back)
        with here.here():
            return cargo.copy(SESSION, op, k.pop("link", None) or Link(there), **k)

    def plan(self, back=False, **k):
        here, there = self.ends(back)
        with here.here():
            return cargo.plan(SESSION, Link(there), **k)

    def depart(self, op=OP, back=False):
        here, there = self.ends(back)
        with here.here():
            cargo.fence(SESSION, op)
            return cargo.final(SESSION, op, Link(there))

    def arrive(self, op=OP, back=False):
        with self.ends(back)[1].here():
            out = cargo.place(op)
            said = cargo.verify(op)
            self.assertEqual([], said["differences"])
            return out

    def settle(self, op=OP, back=False):
        here, there = self.ends(back)
        with there.here():
            cargo.settle(op, {"name": here.name, "host": "ssh-" + here.name})
        with here.here():
            cargo.settle(op, {"name": there.name, "host": "ssh-" + there.name})

    def move(self, op=OP, back=False):
        self.copy(op, back)
        self.depart(op, back)
        out = self.arrive(op, back)
        self.settle(op, back)
        return out

    def same_tree(self, path, but=()):
        a, b = snapshot(path), snapshot(self.rig.there(path))
        for rel in but:
            a.pop(rel, None), b.pop(rel, None)
        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual([], [r for r in a if a[r] != b[r]])


class Conversation(Case):
    def big(self, n=5, seed=1):
        r = random.Random(seed)
        return "".join(json.dumps({"uuid": "%032x" % r.getrandbits(128), "body": "%x" % r.getrandbits(8 * 900)}) + "\n"
                       for _ in range(n * 600))

    def test_whole_move(self):
        path = self.rig.session(self.A.home)
        self.move()
        self.assertFalse(os.path.exists(path))
        self.assertEqual(read(os.path.join(self.A.state, "moved", SESSION, OP, "projects", self.rig.slug, SESSION + ".jsonl")),
                         read(self.rig.there(path)))
        self.same_tree(os.path.join(self.rig.folder, SESSION))
        job = os.path.join(self.B.config, "jobs", SESSION[:8])
        self.assertEqual(["state.json", "tmp"], sorted(os.listdir(job)))
        self.assertTrue(os.path.isdir(os.path.join(self.B.config, "session-env", SESSION)))
        self.assertEqual([], [n for n in os.listdir(os.path.join(self.B.state, "moves", OP, "cargo")) if n in ("stage", "index", "prep")])

    def test_grown_transcript_sends_its_end_alone(self):
        path = self.rig.session(self.A.home, extra=self.big(8))
        first = self.copy()
        self.assertGreater(first["sent"], 3 << 20)
        with open(path, "a") as f:
            f.write('{"new": "row"}\n')
        again = self.copy()
        self.assertLess(again["sent"], 20000)
        self.assertEqual(again["files"], 1)
        self.assertLess(self.copy()["sent"], 5000)
        self.depart()
        self.arrive()
        self.assertTrue(read(self.rig.there(path)).endswith(b'{"new": "row"}\n'))

    def test_row_cut_out_sends_little(self):
        path = self.rig.session(self.A.home, extra=self.big(12))
        self.copy()
        rows = read(path).splitlines(True)
        with open(path, "wb") as f:
            f.write(b"".join(rows[:1500] + rows[1501:] + [b'{"later": 1}\n']))
        self.assertLess(self.copy()["sent"], 2 << 20)
        self.depart()
        self.arrive()
        self.assertEqual(read(os.path.join(self.A.state, "moved", SESSION, OP, "projects", self.rig.slug, SESSION + ".jsonl")),
                         read(self.rig.there(path)))

    def test_changed_in_the_middle_put_in_and_cut_short(self):
        path = self.rig.session(self.A.home, extra=self.big(6))
        self.copy()
        data = bytearray(read(path))
        data[3 << 20:(3 << 20) + 5] = b"ABCDE"
        write(path, bytes(data))
        self.assertLess(self.copy()["sent"], 2 << 20)
        data = data[:1 << 20] + b"more " * 1000 + data[1 << 20:]
        write(path, bytes(data))
        self.assertLess(self.copy()["sent"], 3 << 20)
        write(path, bytes(data[:2 << 20]))
        self.copy()
        self.depart()
        self.arrive()
        self.assertEqual(bytes(data[:2 << 20]), read(self.rig.there(path)))

    def test_transcript_changes_folder_between_passes(self):
        path = self.rig.session(self.A.home, extra=self.big(5))
        self.copy()
        new = os.path.join(self.A.config, "projects", "-elsewhere")
        os.makedirs(new)
        for name in (SESSION, SESSION + ".jsonl"):
            os.rename(os.path.join(self.rig.folder, name), os.path.join(new, name))
        self.assertLess(self.copy()["sent"], 20000)
        self.depart()
        self.arrive()
        self.assertTrue(os.path.exists(os.path.join(self.B.config, "projects", "-elsewhere", SESSION + ".jsonl")))
        self.assertFalse(os.path.exists(self.rig.there(path)))

    def test_transcript_changes_folder_during_a_pass(self):
        self.rig.session(self.A.home)
        new, run = os.path.join(self.A.config, "projects", "-elsewhere"), cargo.Pass.run

        def moved(p, found):
            os.makedirs(new)
            for name in (SESSION, SESSION + ".jsonl"):
                os.rename(os.path.join(self.rig.folder, name), os.path.join(new, name))
            return run(p, found)
        with mock.patch.object(cargo.Pass, "run", moved):
            self.assertTrue(self.copy()["moved"])
        self.assertFalse(self.copy()["moved"])
        self.depart()
        self.arrive()
        self.assertTrue(os.path.exists(os.path.join(self.B.config, "projects", "-elsewhere", SESSION, "tool-results", "r1.txt")))

    def test_a_small_file_grows_large_while_it_is_read(self):
        path, walk = self.rig.session(self.A.home), cargo.walk

        def late(unit, root, unread=None):
            out = walk(unit, root, unread)
            if unit["kind"] == "transcript" and os.path.getsize(root) < 1 << 20:
                with open(root, "a") as f:
                    f.write(self.big(3))
            return out
        self.copy()
        with mock.patch.object(cargo, "walk", late):
            self.depart()
        self.arrive()
        self.assertGreater(os.path.getsize(self.rig.there(path)), 3 << 20)

    def test_a_file_that_never_holds_still(self):
        self.rig.session(self.A.home)
        note, really = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/deep/note"), cargo.read_small
        probe = os.path.join(self.rig.root, "probe")
        try:
            wire.clone(note, probe, whole=True)
            whole = True
        except OSError:
            whole = False

        def torn(path):
            st, data, _ = really(path)
            return st, data, path != note
        self.copy()
        write(note, "more\n")
        with mock.patch.object(cargo, "read_small", torn), mock.patch.object(cargo, "ROUNDS", 1):
            if not whole:   # this filesystem has no way to hold it still
                with self.assertRaisesRegex(cargo.Refused, "changes faster than it can be read"):
                    self.depart()
                return
            said = self.depart()
        self.assertIn(note, [n[0] for n in said["notes"]])
        self.arrive()
        self.assertEqual(b"more\n", read(self.rig.there(note)))

    def test_same_size_and_time_with_other_bytes(self):
        self.rig.session(self.A.home)
        note = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/deep/note")
        self.copy()
        at = os.lstat(note).st_mtime_ns
        write(note, "krow\n")
        os.utime(note, ns=(at, at))
        self.move()
        self.assertEqual(b"krow\n", read(self.rig.there(note)))

    def test_what_is_built_on_a_file_outside_the_stage_is_read_back(self):
        """A copy at its place, or behind the fence, that changes after it was offered as a base."""
        self.rig.session(self.A.home)
        old = os.urandom(3 << 20)
        path = write(self.B.at("home/x"), old)
        unit = {"key": "u", "kind": "transcript", "shape": "file", "path": path, "rule": "own"}
        with self.B.here():
            for built, op, session in (("equal", OP, SESSION), ("open", OP2, OLDER)):
                there = landing.Landing(op, session, create=True)
                there.units([unit])
                there.begin({"key": "u"})
                size, grid, _ = there.ask({"key": "u", "files": [["", len(old), None]]})["has"][0]
                self.assertEqual(len(old), size)
                with open(path, "r+b") as f:
                    f.seek(1 << 20)
                    f.write(b"changed")
                head = {"key": "u", "rel": "", "mode": 0o600, "mtime": 5}
                if built == "equal":
                    said = there.equal(head)
                else:
                    new = old + b"end"
                    there.open(dict(head, rebuild=False))
                    there.data({"at": len(old)}, b"end")
                    said = there.close(dict(head, size=len(new), grid=grid + [wire.block_id(b"end")]))
                there.end()
                self.assertEqual({"torn": True}, said)
                write(path, old)

    def test_a_pasted_text(self):
        paste = write(os.path.join(self.A.config, "paste-cache/0123456789abcdef.txt"), "a long text\n")
        write(os.path.join(self.A.config, "paste-cache/1123456789abcdef.txt"), "another session's\n")
        self.rig.session(self.A.home, extra='{"type":"user","text":"see %s"}\n' % paste)
        self.move()
        self.assertEqual(["0123456789abcdef.txt"], os.listdir(os.path.dirname(self.rig.there(paste))))

    def test_a_clone_outside_is_not_a_folder_to_copy(self):
        folder = os.path.join(self.A.home, ".local/share/mine")
        call = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls ~/.local/share/mine"}}]}}, separators=(",", ":")) + "\n"
        self.rig.session(self.A.home, extra=call * 4)
        with self.A.here():
            git(self.A.root, "init", "-q", folder)
        for options in ({}, {"with": [folder]}):
            said = self.plan(options=options)
            self.assertEqual([(folder, "checkout")], [(i["path"], i["kind"]) for i in said["left"]])

    def test_links_into_an_older_session(self):
        self.rig.session(self.A.home, extra='{"x": "%s/projects/old-slug/%s/tool-results/t9.txt"}\n' % (self.A.config, OLDER))
        old = os.path.join(self.A.config, "projects", "old-slug", OLDER)
        target = write(os.path.join(old, "subagents", "agent-old.jsonl"), "older\n")
        write(os.path.join(old, "subagents", "agent-other.jsonl"), "not linked\n")
        write(os.path.join(old, "tool-results", "t9.txt"), "a result it names\n")
        os.symlink(target, os.path.join(self.rig.folder, SESSION, "subagents", "agent-old.jsonl"))
        self.move()
        there = os.path.join(self.B.config, "projects", "old-slug", OLDER)
        self.assertEqual(["agent-old.jsonl"], os.listdir(os.path.join(there, "subagents")))
        self.assertEqual(b"a result it names\n", read(os.path.join(there, "tool-results", "t9.txt")))
        self.assertEqual(target, os.readlink(self.rig.there(os.path.join(self.rig.folder, SESSION, "subagents", "agent-old.jsonl"))))

    def test_what_never_travels(self):
        self.rig.session(self.A.home)
        tmp = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp")
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(os.path.join(tmp, "s"))
        write(os.path.join(tmp, "server.pid"), "4711\n")
        write(os.path.join(tmp, "Cargo.lock"), "a lock that is none\n")
        write(os.path.join(self.A.config, "tasks", SESSION, ".lock"), "")
        write(os.path.join(self.A.config, "tasks", SESSION, "1.json"), "{}")
        self.move()
        self.assertEqual(["Cargo.lock", "deep"], sorted(os.listdir(self.rig.there(tmp))))
        self.assertEqual(["1.json"], os.listdir(os.path.join(self.B.config, "tasks", SESSION)))

    def test_times(self):
        self.rig.session(self.A.home)
        now, sub = time.time(), os.path.join(self.rig.folder, SESSION, "subagents")
        write(os.path.join(sub, "agent-young.jsonl"), "y\n", now - 5 * 86400)
        write(os.path.join(sub, "agent-old.jsonl"), "o\n", now - 40 * 86400)
        note = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp", "deep", "note")
        os.utime(note, ns=(1, 1700000000123456789))
        self.move()
        age = lambda name: (now - os.stat(os.path.join(self.rig.there(sub), name)).st_mtime) / 86400
        self.assertAlmostEqual(5, age("agent-young.jsonl"), 2)
        self.assertTrue(2.5 < age("agent-old.jsonl") < 3.5)
        self.assertEqual(1700000000123456789, os.stat(self.rig.there(note)).st_mtime_ns)

    def test_odd_names_modes_and_kinds(self):
        self.rig.session(self.A.home)
        tmp = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp")
        write(os.path.join(tmp, "a b\n\u00e9.txt"), "odd\n")
        os.chmod(write(os.path.join(tmp, "run.sh"), "#!/bin/sh\n"), 0o755)
        os.chmod(write(os.path.join(tmp, "ro"), "r\n"), 0o400)
        write(os.path.join(tmp, "shut", "in"), "i\n")
        os.makedirs(os.path.join(tmp, "empty", "deeper"))
        os.symlink("nowhere", os.path.join(tmp, "dangling"))
        os.chmod(os.path.join(tmp, "shut"), 0o500)
        write(os.path.join(tmp, "empty.txt"), "")
        self.copy()
        os.unlink(os.path.join(tmp, "dangling"))   # a link becomes a folder, a folder a file
        write(os.path.join(tmp, "dangling", "x"), "x\n")
        shutil.rmtree(os.path.join(tmp, "empty"))
        write(os.path.join(tmp, "empty"), "now a file\n")
        self.depart()
        self.arrive()
        self.same_tree(tmp)
        self.assertEqual(0o755, os.stat(self.rig.there(os.path.join(tmp, "run.sh"))).st_mode & 0o777)
        self.assertEqual(0o500, os.stat(self.rig.there(os.path.join(tmp, "shut"))).st_mode & 0o777)

    def test_plan_writes_nothing(self):
        self.rig.session(self.A.home, extra="".join(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {
            "command": "ls ~/.local/share/mine && cat ~/.local/share/large/x; ssh -o A=b buildbox ls"}}]}}, separators=(",", ":")) + "\n" for _ in range(4)))
        write(os.path.join(self.A.home, ".local/share/mine/data"), "d" * 100)
        write(os.path.join(self.A.home, ".local/share/large/x"), "d" * 5000)
        before = snapshot(self.rig.root)
        said = self.plan(options={"folder_limit": 1000})
        self.assertEqual(before, snapshot(self.rig.root))
        self.assertEqual([], said["refused"])
        self.assertIn("outside:" + os.path.join(self.A.home, ".local/share/mine/"), [i["key"] for i in said["items"]])
        self.assertEqual([os.path.join(self.A.home, ".local/share/large")], [i["path"] for i in said["left"]])
        self.assertEqual({"buildbox": 4}, said["hosts"])

    def test_folder_outside_never_overwrites(self):
        call = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls ~/.local/share/mine"}}]}}, separators=(",", ":")) + "\n"
        self.rig.session(self.A.home, extra=call * 4)
        write(os.path.join(self.A.home, ".local/share/mine/data"), "A's")
        theirs = write(os.path.join(self.B.home, ".local/share/mine/data"), "other work here")
        said = self.plan()
        self.assertEqual([], said["refused"])
        self.assertEqual([os.path.join(self.A.home, ".local/share/mine")], [i["path"] for i in said["left"]])
        self.move()
        self.assertEqual(b"other work here", read(theirs))

    def test_a_file_is_no_folder_even_when_the_folder_is_empty(self):
        self.rig.session(self.A.home)
        path = write(self.A.at("scratch"), "mine")
        os.mkdir(self.rig.there(path))
        said = self.plan(options={"with": [path]})
        self.assertEqual([], said["refused"])
        self.assertEqual([path], [i["path"] for i in said["left"] if i["why"]])
        self.assertNotIn(path, [i["path"] for i in said["items"]])

    def test_the_look_sees_what_would_block_the_seal(self):
        # All three shapes can name a directory, a link or a file. A socket or pipe never comes,
        # but one at a name that would be put down is not an empty space.
        def make(path, kind):
            if kind == "file":
                write(path, "mine")
            elif kind == "link":
                os.symlink("nowhere", path)
            elif kind == "folder":
                os.mkdir(path)
            else:
                os.mkfifo(path)

        units = []
        for shape in ("file", "files", "tree"):
            for here in ("file", "folder", "link"):
                for there in ("file", "folder", "link", "pipe"):
                    if here == there:
                        continue
                    key = "-".join((shape, here, there))
                    for m, kind in ((self.A, here), (self.B, there)):
                        os.mkdir(m.at(key))
                        make(m.at(key, "x"), kind)
                    units.append(dict(key=key, path=self.A.at(key, "x") if shape == "file" else self.A.at(key),
                                      shape=shape, kind="launch", rule="own", only=["x"]))
        found = dict(units=units, worktrees=[], checkouts=[])
        with self.A.here(), cargo.far_end(Link(self.B)) as far:
            source = cargo.Source(SESSION)
            refused, dropped = cargo.weigh(source, found, cargo.ask_look(source, far, found))
        self.assertEqual([], dropped)
        self.assertEqual({u["key"] for u in units}, {r["key"] for r in refused})

    def test_the_folder_above_a_named_file_is_not_a_file_or_a_link(self):
        self.rig.session(self.A.home)
        folder = os.path.join(self.A.config, "projects", "older", OLDER)
        name = write(os.path.join(folder, "subagents", "a.jsonl"), "old")
        os.symlink(name, os.path.join(self.rig.folder, SESSION, "subagents", "agent-old.jsonl"))
        path = write(self.rig.there(os.path.dirname(name)), "a file")
        self.assertTrue(self.plan()["refused"])
        os.unlink(path)
        os.symlink(self.B.at("elsewhere"), path)
        self.assertTrue(self.plan()["refused"])

    def test_a_kind_change_where_the_other_end_also_changed(self):
        self.rig.session(self.A.home)
        folder = self.A.at("home/.local/share/mine")
        note = write(os.path.join(folder, "note"), "mine")
        os.chmod(note, 0o600)
        self.copy(options={"with": [folder]})
        self.depart()
        self.arrive()
        self.settle()
        os.unlink(note)
        os.mkdir(note)
        other = self.rig.there(folder)
        self.assertEqual([], self.plan(back=True)["left"], "the incoming file did not change: the new folder stays")
        os.chmod(self.rig.there(note), 0o700)
        self.assertEqual([other], [i["path"] for i in self.plan(back=True)["left"]], "same bytes, but changed at both ends")
        os.chmod(self.rig.there(note), 0o600)
        os.mkdir(os.path.join(folder, "new"))
        write(os.path.join(other, "new"), "made meanwhile")
        self.assertEqual([other], [i["path"] for i in self.plan(back=True)["left"]], "even an empty new folder is not ours")

    def test_a_conflict_first_seen_at_the_seal_still_refuses(self):
        self.rig.session(self.A.home)
        scratch = self.A.at("scratch")
        write(os.path.join(scratch, "early"), "already copied")
        self.copy(options={"with": [scratch]})
        write(os.path.join(scratch, "late"), "from here")
        write(self.rig.there(os.path.join(scratch, "late", "work")), "theirs")
        with self.assertRaisesRegex(cargo.Refused, "late"):
            self.depart()
        self.assertEqual({"late": None, "late/work": b"theirs"}, snapshot(self.rig.there(scratch)))

    def test_a_folder_nobody_named_stays_when_another_took_its_place_meanwhile(self):
        call = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls ~/.local/share/mine"}}]}}, separators=(",", ":")) + "\n"
        self.rig.session(self.A.home, extra=call * 4)
        path = os.path.join(self.A.home, ".local/share/mine")
        write(os.path.join(path, "log"), "from here")
        self.copy()
        write(self.rig.there(os.path.join(path, "log")), "of another session that arrived meanwhile")
        final = self.depart()
        self.arrive()
        self.assertEqual([(path, "%s/log is there with other content" % path)], [tuple(d) for d in final["dropped"]])
        self.assertEqual({"log": b"of another session that arrived meanwhile"}, snapshot(self.rig.there(path)))

    def test_a_named_folder_inside_one_that_would_stay_refuses_then(self):
        call = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls ~/.local/share/mine"}}]}}, separators=(",", ":")) + "\n"
        self.rig.session(self.A.home, extra=call * 4)
        path = os.path.join(self.A.home, ".local/share/mine")
        write(os.path.join(path, "log"), "from here")
        write(os.path.join(path, "part", "file"), "wanted there")
        self.copy(options={"with": [os.path.join(path, "part")]})
        write(self.rig.there(os.path.join(path, "log")), "of another session that arrived meanwhile")
        with self.assertRaisesRegex(cargo.Refused, "mine/part lies inside a folder that stays behind"):
            self.depart()

    def test_a_unit_inside_one_dropped_stays_with_it(self):
        self.rig.session(self.A.home)
        root, part = self.A.at("scratch"), self.A.at("scratch/part")
        write(os.path.join(part, "file"), "mine")
        other = self.B.at("elsewhere")
        os.mkdir(other)
        os.symlink(other, self.rig.there(root))
        options = {"with": [part, root]}
        plan = self.plan(options=options)
        self.assertEqual({root, part}, {i["path"] for i in plan["left"]})
        self.copy(options=options)
        final = self.depart()
        self.arrive()
        self.assertEqual({root, part}, {path for path, _ in final["dropped"]})
        self.assertEqual({}, snapshot(other))

    def test_a_path_blocked_earlier_but_brought_is_not_said_to_stay(self):
        self.rig.session(self.A.home)
        path = write(self.A.at("scratch"), "a file")
        os.mkdir(self.rig.there(path))
        options = {"with": [path]}
        self.assertEqual([path], [x["path"] for x in self.plan(options=options)["left"]])
        self.copy(options=options)
        os.unlink(path)
        write(os.path.join(path, "note"), "a folder now")
        final = self.depart()
        self.arrive()
        self.assertEqual(b"a folder now", read(self.rig.there(os.path.join(path, "note"))))
        self.assertFalse(final["dropped"])

    def test_a_folder_that_grew_too_large_is_said_to_stay(self):
        call = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": "ls ~/.local/share/mine"}}]}}, separators=(",", ":")) + "\n"
        self.rig.session(self.A.home, extra=call * 4)
        path = os.path.join(self.A.home, ".local/share/mine")
        note = write(os.path.join(path, "file"), "fits")
        options = {"folder_limit": 100}
        self.assertIn(path, [x["path"] for x in self.plan(options=options)["items"]])
        self.copy(options=options)
        write(note, "x" * 200)
        final = self.depart()
        self.arrive()
        self.assertFalse(os.path.lexists(self.rig.there(path)))
        self.assertEqual([path], [p for p, why in final["dropped"] if "larger" in why])

    def test_a_file_in_the_way_refuses(self):
        path = self.rig.session(self.A.home)
        write(self.rig.there(path), read(path)[::-1])   # of the same size
        said = self.plan()
        self.assertEqual(["transcript"], [r["key"] for r in said["refused"]])
        write(self.rig.there(path), read(path))
        self.assertEqual([], self.plan()["refused"])
        write(self.rig.there(path), "another conversation\n")
        with self.assertRaisesRegex(cargo.Refused, "is there with other content"):
            self.copy()

    def test_a_file_that_appears_before_placing_refuses_and_changes_nothing(self):
        path = self.rig.session(self.A.home)
        self.copy()
        self.depart()
        write(self.rig.there(path), "another conversation\n")
        before = snapshot(self.B.config)
        with self.B.here(), self.assertRaisesRegex(cargo.Refused, "is there with other content"):
            cargo.place(OP)
        self.assertEqual(before, snapshot(self.B.config))

    def test_fresh_puts_the_conversation_back_as_it_came(self):
        path = self.rig.session(self.A.home)
        self.copy()
        self.depart()
        self.arrive()
        came = read(self.rig.there(path))
        with open(self.rig.there(path), "a") as f:
            f.write("a row of a start that did not hold\n")
        with self.B.here():
            cargo.fresh(OP)
            cargo.fresh(OP)
        self.assertEqual(came, read(self.rig.there(path)))


class Fence(Case):
    def test_and_back(self):
        self.rig.session(self.A.home)
        before = snapshot(self.A.config)
        with self.A.here():
            first = cargo.fence(SESSION, OP)
            self.assertEqual([], first["again"])
            self.assertEqual(first, cargo.fence(SESSION, OP))
            job = os.path.join(self.A.config, "jobs", SESSION[:8])
            self.assertEqual(["tmp"], os.listdir(job))
            cargo.unfence(SESSION, OP)
            self.assertEqual({"back": [], "aside": []}, cargo.unfence(SESSION, OP))
        self.assertEqual({k: v for k, v in before.items()}, {k: v for k, v in snapshot(self.A.config).items() if not k.startswith("sminos/moved")})

    def test_cut_between_any_two_renames(self):
        self.rig.session(self.A.home)
        before, rename = snapshot(os.path.join(self.A.config, "projects")), os.rename
        for stop in range(4):
            for step, then in ((cargo.fence, cargo.unfence), (cargo.fence, cargo.fence)):
                left = [stop]

                def cut(a, b):
                    if not left[0]:
                        raise KeyboardInterrupt
                    left[0] -= 1
                    rename(a, b)
                with self.A.here():
                    try:
                        with mock.patch.object(os, "rename", cut):
                            step(SESSION, OP)
                    except KeyboardInterrupt:
                        pass
                    self.assertEqual([], then(SESSION, OP).get("again", []))
                    cargo.unfence(SESSION, OP)
                self.assertEqual(before, snapshot(os.path.join(self.A.config, "projects")))
                self.assertEqual({"state.json", "tmp", "adopt.json"}, set(os.listdir(os.path.join(self.A.config, "jobs", SESSION[:8]))))

    def test_what_takes_its_name_is_set_aside(self):
        path = self.rig.session(self.A.home)
        mine = read(path)
        with self.A.here():
            cargo.fence(SESSION, OP)
            write(path, "somebody started something\n")
            self.assertEqual([path], cargo.fence(SESSION, OP)["again"])
            write(path, "and again\n")
            said = cargo.unfence(SESSION, OP)
        self.assertEqual(mine, read(path))
        self.assertEqual(b"and again\n", read(said["aside"][0]))


    def test_cut_on_the_way_back_with_more_than_one(self):
        path = self.rig.session(self.A.home)
        mine = read(path)
        with self.A.here():
            cargo.fence(SESSION, OP)
            write(path, "somebody started something\n")
            cargo.fence(SESSION, OP)
            with mock.patch.object(os, "unlink", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                cargo.unfence(SESSION, OP)
            cargo.unfence(SESSION, OP)
        self.assertEqual(mine, read(path))


class Worktrees(Case):
    def setUp(self):
        super().setUp()
        self.rig.clones()

    def busy(self, name="one"):
        """A worktree with a bit of everything."""
        w = self.rig.worktree(name)
        with self.A.here():
            write(os.path.join(w, "local.txt"), "committed here only\n")
            git(w, "add", "-A")
            git(w, "commit", "-qm", "local only")
            write(os.path.join(w, "src/f1.txt"), "staged one\n")
            git(w, "add", "src/f1.txt")
            write(os.path.join(w, "src/f1.txt"), "and changed after\n")
            write(os.path.join(w, "src/f2.txt"), "changed, not staged\n")
            os.unlink(os.path.join(w, "src/f3.txt"))
            git(w, "rm", "-q", "src/f4.txt")
            write(os.path.join(w, "new file"), "untracked\n")
            write(os.path.join(w, "x.ign"), "ignored\n")
            write(os.path.join(w, "build/out"), "ignored too\n")
            write(os.path.join(w, "intent"), "i\n")
            git(w, "add", "-N", "intent")
            os.symlink("src/f1.txt", os.path.join(w, "link"))
        return w

    def git_state(self, w):
        m = self.A if w.startswith(self.A.root) else self.B
        with m.here():
            return [git(w, *args, check=False) for args in (
                ["status", "--porcelain=v2", "--ignored"], ["rev-parse", "HEAD", "HEAD^{tree}"], ["symbolic-ref", "HEAD"],
                ["ls-files", "-s", "-v"], ["log", "--format=%H %s", "-5"], ["diff"], ["diff", "--cached"], ["reflog", "--format=%H %gs"],
                ["rev-parse", "MERGE_HEAD", "REBASE_HEAD", "ORIG_HEAD"])]

    def test_equal_at_both_ends(self):
        w = self.busy()
        before = self.git_state(w)
        self.rig.session(w)
        os.chmod(w, 0o750)
        self.assertEqual([], self.plan()["refused"])
        self.move()
        self.assertEqual(0o750, os.stat(self.rig.there(w)).st_mode & 0o777)
        self.assertEqual(0o700, os.stat(os.path.join(self.B.config, "projects")).st_mode & 0o777)
        self.same_tree(w, but=[".git"])
        self.assertEqual(before, self.git_state(self.rig.there(w)))
        self.assertEqual(before, self.git_state(w))
        with self.B.here():
            git(self.rig.there(w), "fsck", "--strict")
            self.assertEqual("ssh-A:" + self.A.repo, git(self.B.repo, "config", "remote.A.url"))
        self.assertEqual([], [n for n in os.listdir(self.B.at("repo/.git/objects/pack")) if n.endswith(".keep")])

    def test_files_the_clone_has_do_not_travel(self):
        w = self.rig.worktree("one")
        self.rig.session(w)
        with self.A.here():
            for i in range(40):
                write(os.path.join(w, "r%d" % i), os.urandom(20000))
            git(w, "add", "-A")
            git(w, "commit", "-qm", "random")
            git(w, "push", "-q", "origin", "b-one")
        with self.B.here():
            git(self.B.repo, "fetch", "-q")
        self.assertLess(self.copy()["sent"], 60000)
        self.depart()
        self.arrive()
        self.same_tree(w, but=[".git"])

    def test_half_done_merge_and_rebase(self):
        for how in ("merge", "rebase"):
            w = self.rig.worktree(how)
            with self.A.here():
                write(os.path.join(w, "README"), "ours\n")
                git(w, "commit", "-qam", "ours")
                git(w, "branch", "other-" + how, "origin/main")
                git(self.A.repo, "worktree", "add", "-q", self.A.at("t-" + how), "other-" + how)
                write(self.A.at("t-" + how, "README"), "theirs\n")
                git(self.A.at("t-" + how), "commit", "-qam", "theirs")
                git(w, how, "other-" + how, check=False)
                write(os.path.join(w, "src/f1.txt"), "resolved elsewhere\n")
                git(w, "add", "src/f1.txt")
        merge, rebase = [self.A.at("repo/.claude/worktrees", h) for h in ("merge", "rebase")]
        self.rig.session(merge)
        write(os.path.join(self.rig.folder, SESSION, "subagents", "agent-w.meta.json"), json.dumps({"worktreePath": rebase}))
        states = [self.git_state(w) for w in (merge, rebase)]
        self.assertIn("u UU", states[0][0])
        self.move()
        self.assertEqual(states, [self.git_state(self.rig.there(w)) for w in (merge, rebase)])
        with self.B.here():
            write(os.path.join(self.rig.there(rebase), "README"), "both\n")
            git(self.rig.there(rebase), "add", "README")
            git(self.rig.there(rebase), "-c", "core.editor=true", "rebase", "--continue")
            self.assertEqual("refs/heads/b-rebase", git(self.rig.there(rebase), "symbolic-ref", "HEAD"))

    def test_sparse_checkout_and_detached(self):
        w = self.rig.worktree("one")
        with self.A.here():
            git(w, "sparse-checkout", "set", "--cone", "src")
            git(w, "checkout", "-q", "--detach")
            write(os.path.join(w, "src/f1.txt"), "d\n")
            git(w, "commit", "-qam", "detached work")
        before = self.git_state(w)
        self.rig.session(w)
        self.move()
        self.assertEqual(before, self.git_state(self.rig.there(w)))
        with self.B.here():
            self.assertEqual("src", git(self.rig.there(w), "sparse-checkout", "list"))

    def test_submodule(self):
        with self.A.here():
            sub = self.A.at("sub")
            git(self.rig.root, "init", "-q", sub)
            write(os.path.join(sub, "s"), "s\n")
            git(sub, "add", "-A")
            git(sub, "commit", "-qm", "s")
            w = self.rig.worktree("one")
            git(w, "-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "mod")
            git(w, "commit", "-qm", "with a submodule")
            write(os.path.join(w, "mod/s"), "changed in it\n")
        self.rig.session(w)
        before = self.git_state(w)
        self.move()
        self.assertEqual(before, self.git_state(self.rig.there(w)))
        with self.B.here():
            self.assertEqual("s", git(self.rig.there(w) + "/mod", "log", "--format=%s"))

    def test_conflicts_refuse_in_the_plan_and_change_nothing(self):
        w = self.busy()
        self.rig.session(w)
        there = self.rig.there(w)

        def refused(fragment):
            there = lambda: {k: v for k, v in snapshot(self.B.root).items() if not k.startswith("home/.claude/sminos/")}
            before = there()
            self.assertIn(fragment, "; ".join("%s %s" % (r["path"], r["why"]) for r in self.plan()["refused"]))
            with self.assertRaises(cargo.Refused):
                self.copy()
            self.assertEqual(before, there())
        with self.B.here():
            git(self.B.repo, "branch", "b-one", git(self.B.repo, "commit-tree", "-m", "made there", "main^{tree}"))
        refused("refs/heads/b-one is at")
        with self.B.here():
            git(self.B.repo, "branch", "-D", "b-one")
            git(self.B.repo, "symbolic-ref", "refs/heads/b-one", "refs/heads/main")   # behind, but it stands for another
        refused("refs/heads/b-one is at")
        with self.B.here():
            git(self.B.repo, "symbolic-ref", "-d", "refs/heads/b-one")
            git(self.B.repo, "worktree", "add", "-q", there, "main", "--detach")
        refused("no move put or left it there")
        shutil.rmtree(there)
        refused("its folder is gone")
        os.rename(self.B.repo, self.B.repo + ".x")
        refused("is not cloned there")

    def test_a_branch_only_behind_there_goes_forward_and_back_again(self):
        w = self.busy()
        self.rig.session(w)
        at = lambda m: git(m.repo, "rev-parse", "b-one")
        with self.B.here():
            git(self.B.repo, "branch", "b-one", "main")
            before = at(self.B)
        self.assertEqual([], self.plan()["refused"])
        self.copy()
        with self.B.here():   # and one that appears during the copy
            git(self.B.repo, "update-ref", "refs/heads/b-one", before)
        self.depart()
        self.arrive()
        with self.A.here():
            here = at(self.A)
        self.assertNotEqual(before, here)
        with self.B.here():
            self.assertEqual(here, at(self.B))
            cargo.take_back(OP)
            self.assertEqual(before, at(self.B))

    def test_a_worktree_removed_during_a_look_is_no_longer_part_of_it(self):
        w, spare = self.rig.worktree("one"), self.rig.worktree("two")
        self.rig.session(w, extra="".join(json.dumps({"cwd": spare}, separators=(",", ":")) + "\n" for _ in range(3)))
        self.assertIn(spare, [x["path"] for x in self.plan()["worktrees"]])
        real_status, real_state = cargo.gitside.status, cargo.git_state
        once = threading.Lock()   # the trees are looked at on several threads, and it is removed once

        def removed(*a, then):
            with once:
                if os.path.isdir(spare):
                    with self.A.here():
                        git(self.A.repo, "worktree", "remove", "--force", spare)
            return then(*a)
        with mock.patch.object(cargo.gitside, "status", lambda *a: removed(*a, then=real_status)):
            said = self.plan()
        self.assertEqual([w], [x["path"] for x in said["worktrees"]])
        self.assertEqual([], said["refused"])
        spare_two, chosen = self.rig.worktree("three"), cargo.finding.Finder.folders
        self.rig.session(w, extra="".join(json.dumps({"cwd": spare_two}, separators=(",", ":")) + "\n" for _ in range(3)))

        def between(*a):   # after it was chosen, before its own git folder is looked up
            if os.path.isdir(spare_two):
                with self.A.here():
                    git(self.A.repo, "worktree", "remove", "--force", spare_two)
            return chosen(*a)
        with mock.patch.object(cargo.finding.Finder, "folders", between):
            self.assertEqual([w], [x["path"] for x in self.plan()["worktrees"]])
        self.rig.session(w, extra="".join(json.dumps({"cwd": spare}, separators=(",", ":")) + "\n" for _ in range(3)))
        self.rig.worktree("two", "b-again")
        with mock.patch.object(cargo, "git_state", lambda *a: removed(*a, then=real_state)):
            self.copy()

    def test_branch_checked_out_elsewhere_refuses(self):
        w = self.rig.worktree("one")
        self.rig.session(w)
        with self.B.here():
            git(self.B.repo, "checkout", "-qb", "b-one")
        self.assertIn("is checked out at", self.plan()["refused"][0]["why"])

    def test_what_came_with_the_session_goes_on_with_it(self):
        """Brought by `with` the first time, and named by nothing: it comes back, with what was done to it there."""
        w, two = self.rig.worktree("one"), self.rig.worktree("two")
        self.rig.session(w)
        mine = os.path.join(self.A.home, ".local/share/mine")
        write(os.path.join(mine, "data"), "d" * 100)
        self.copy(options={"with": [two, mine]})
        self.depart()
        self.arrive()
        self.settle()
        with self.B.here():
            write(os.path.join(self.rig.there(two), "src/f1.txt"), "done at B\n")
            git(self.rig.there(two), "commit", "-qam", "at B")
        write(os.path.join(self.rig.there(mine), "more"), "made at B\n")
        said = self.plan(back=True, options={"folder_limit": 10})
        self.assertEqual("it came with the session", {t["path"]: t["why"] for t in said["worktrees"]}[self.rig.there(two)])
        self.assertEqual("it came with the session", {i["path"]: i.get("why") for i in said["items"]}[self.rig.there(mine)])
        without = {"without": [self.rig.there(two), self.rig.there(mine)]}
        said = self.plan(back=True, options=without)
        self.assertEqual(set(without["without"]), {i["path"] for i in said["left"] if i["why"] == "left out as asked"})
        self.move(OP2, back=True)
        self.same_tree(two, but=[".git"])
        self.assertEqual(self.git_state(two), self.git_state(self.rig.there(two)))
        self.assertEqual(b"made at B\n", read(os.path.join(mine, "more")))
        self.assertEqual({w, two}, {t["path"] for t in self.plan()["worktrees"]})

    def test_worktrees_below_a_folder_and_named_from_beside(self):
        one, two, three, four = [self.rig.worktree(n, n.replace("/", "-")) for n in ("team/one", "team/two", "team/three", "team/four")]
        plain = self.rig.worktree("plain")

        def call(name, **given):
            return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": given}]},
                               "cwd": one}, separators=(",", ":")) + "\n"
        self.rig.session(one, extra=call("Bash", command="ls %s/src" % two) * 12 + call("Bash", command="cat ../two/README") * 12
                         + call("Bash", command="date >> ../three/src/x") + call("Read", file_path=four + "/README") * 2
                         + call("Edit", file_path=plain + "/README", old_string="a", new_string="b"))
        said = self.plan()
        self.assertEqual({one: "the session worked in it", two: "the session's calls name it 24 times"},
                         {t["path"]: t["why"] for t in said["worktrees"]})
        self.assertEqual({three, plain}, {i["path"] for i in said["left"]})
        self.assertIn("written to or entered", said["left"][0]["why"])

    def test_branch_a_rebase_elsewhere_goes_back_to_refuses(self):
        w = self.rig.worktree("one")
        self.rig.session(w)
        write(self.B.at("repo/.git/rebase-merge/head-name"), "refs/heads/b-one\n")
        self.assertIn("is checked out at", self.plan()["refused"][0]["why"])

    def test_a_branch_carried_before_and_checked_out_there_since_refuses(self):
        w = self.rig.worktree("one")
        self.rig.session(w)
        self.move()
        there = self.rig.there(w)
        with self.B.here():
            git(there, "checkout", "-qb", "two")
        self.move(OP2, back=True)
        with self.B.here():
            git(there, "checkout", "-q", "--detach")
            git(self.B.repo, "checkout", "-q", "b-one")
        with self.A.here():
            git(w, "checkout", "-q", "b-one")
            git(w, "commit", "-q", "--allow-empty", "-m", "on")
            git(w, "checkout", "-q", "two")
        self.assertIn(["refs/heads/b-one", "is checked out at " + self.B.repo], [[r["path"], r["why"]] for r in self.plan()["refused"]])

    def test_a_worktree_without_an_index(self):
        w = self.A.at("repo/.claude/worktrees/bare")
        with self.A.here():
            git(self.A.repo, "worktree", "add", "-q", "--no-checkout", "-b", "bare", w, "origin/main")
        self.rig.session(w)
        self.move()
        self.assertEqual([".git"], os.listdir(self.rig.there(w)))

    def test_a_tracked_file_that_matches_an_ignore_pattern_is_work(self):
        w = self.rig.worktree("one")
        path = write(os.path.join(w, "kept.ign"), "tracked all the same\n")
        with self.A.here():
            git(w, "add", "-f", "kept.ign")
            git(w, "commit", "-qm", "x")
        self.rig.session(w)
        self.move()
        write(path, "changed at A\n")
        self.assertEqual([self.rig.there(path)], [r["path"] for r in self.plan(back=True)["refused"]])

    def test_agent_written_on_at_the_old_place_refuses(self):
        self.rig.session(self.A.home)
        self.move()
        agent = os.path.join(self.rig.folder, SESSION, "subagents/agent-a1.jsonl")
        with open(agent, "a") as f:
            f.write("a row of another life\n")
        self.assertEqual([self.rig.there(agent)], [r["path"] for r in self.plan(back=True)["refused"]])
        with self.assertRaisesRegex(cargo.Refused, "agent-a1.jsonl"):
            self.copy(OP2, back=True)

    def test_settings_of_the_clone_are_given_back(self):
        w = self.rig.worktree("one")
        with self.A.here():
            git(w, "config", "branch.b-one.remote", "origin")
            git(w, "config", "branch.b-one.merge", "refs/heads/main")
        with self.B.here():
            git(self.B.repo, "config", "branch.b-one.remote", "of an older branch")
        self.rig.session(w)
        self.copy()
        self.depart()
        self.arrive()
        said = lambda key: git(self.B.repo, "config", "--get", "branch.b-one." + key, check=False)
        with self.B.here():
            self.assertEqual(("origin", "refs/heads/main"), (said("remote"), said("merge")))
            git(self.B.repo, "config", "branch.b-one.merge", "refs/heads/other")
            cargo.take_back(OP)
            self.assertEqual(("of an older branch", "refs/heads/other"), (said("remote"), said("merge")))

    def test_back_and_again(self):
        w = self.busy()
        path = self.rig.session(w)
        self.move()
        there = self.rig.there(w)
        with self.B.here():   # days of work at B: commits, a new branch, a file gone, others changed
            git(there, "add", "-A")
            git(there, "commit", "-qm", "at B")
            git(there, "checkout", "-qb", "second")
            write(os.path.join(there, "src/f9.txt"), "B's\n")
            git(there, "commit", "-qam", "on the second branch")
            write(os.path.join(there, "src/deep/er.txt"), "new folder\n")
            os.unlink(os.path.join(there, "local.txt"))
            write(os.path.join(there, "x.ign"), "ignored, and other now\n")
            with open(self.rig.there(path), "a") as f:
                f.write("a row from B\n")
            write(os.path.join(self.B.config, "jobs", SESSION[:8], "tmp", "made-at-B"), "b\n")
            os.unlink(os.path.join(self.B.config, "jobs", SESSION[:8], "tmp", "deep", "note"))
        before = self.git_state(there)
        adopt = write(os.path.join(self.A.config, "jobs", SESSION[:8], "adopt.json"), "{}")
        with self.A.here():   # looked at, not worked in
            git(w, "status")
            git(w, "fetch", "-q")
        self.assertEqual([], self.plan(back=True)["refused"])
        first = self.copy(OP2, back=True)
        self.assertLess(first["sent"], 60000)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        self.settle(OP2, back=True)
        self.assertFalse(os.path.exists(adopt))
        self.assertEqual(before, self.git_state(w))
        self.same_tree(w, but=[".git"])
        self.assertTrue(read(path).endswith(b"a row from B\n"))
        self.assertEqual(["made-at-B"], [n for n in os.listdir(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp")) if n != "deep"])
        with self.A.here():
            write(os.path.join(w, "src/f9.txt"), "A's again\n")
            git(w, "commit", "-qam", "back at A")
        before = self.git_state(w)
        self.assertEqual([], self.plan()["refused"])
        self.move(OP3)
        self.assertEqual(before, self.git_state(there))

    def test_work_at_the_old_place_meanwhile_refuses(self):
        w = self.busy()
        self.rig.session(w)
        self.move()
        git_dir = self.A.at("repo/.git/worktrees/one")
        kept = self.A.at("kept")
        for what in ("write", "delete", "stage", "commit", "new"):
            shutil.copytree(w, kept, symlinks=True)
            shutil.copytree(git_dir, kept + ".git", symlinks=True)
            with self.A.here():
                branch = git(w, "rev-parse", "HEAD")
                if what == "write":
                    write(os.path.join(w, "src/f7.txt"), "somebody's\n")
                elif what == "delete":
                    os.unlink(os.path.join(w, "src/f8.txt"))
                elif what == "new":
                    write(os.path.join(w, "fresh"), "new\n")
                elif what == "stage":
                    git(w, "add", "src/f2.txt")
                else:
                    git(w, "commit", "-qm", "by another")
                before = snapshot(w)
            said = self.plan(back=True)
            self.assertTrue(said["refused"], what)
            with self.assertRaises(cargo.Refused):
                self.copy(OP2, back=True)
            self.assertEqual(before, snapshot(w))
            with self.A.here():
                git(self.A.repo, "update-ref", "refs/heads/b-one", branch)
            shutil.rmtree(w)
            shutil.rmtree(git_dir)
            shutil.copytree(kept, w, symlinks=True)
            shutil.copytree(kept + ".git", git_dir, symlinks=True)
            shutil.rmtree(kept)
            shutil.rmtree(kept + ".git")
        self.assertEqual([], self.plan(back=True)["refused"])

    def test_change_between_the_check_and_the_placing_refuses(self):
        w = self.busy()
        self.rig.session(w)
        self.move()
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        write(os.path.join(w, "src/f7.txt"), "at the last moment\n")
        before = snapshot(self.A.root)
        with self.A.here(), self.assertRaisesRegex(cargo.Refused, "changed here since the last move"):
            cargo.place(OP2)
        after = snapshot(self.A.root)
        self.assertEqual(before, after)

    def test_logs_a_command_left_behind_went_on_writing(self):
        w = self.busy()
        self.rig.session(w)
        log = write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp", "run.log"), "started\n")
        self.move()
        write(log, "started\nended\n")
        write(os.path.join(w, "build/late"), "an artefact\n")
        self.assertEqual([], self.plan(back=True)["refused"])
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        with self.A.here():
            self.assertEqual([log], cargo.place(OP2)["kept"])
            self.assertTrue(cargo.verify(OP2)["equal"])
        self.assertEqual(b"started\nended\n", read(log))
        self.assertEqual(b"an artefact\n", read(os.path.join(w, "build/late")))

    def test_changed_at_both_ends(self):
        w = self.busy()
        self.rig.session(w)
        log = write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp", "run.log"), "started\n")
        os.symlink("one", log + ".link")
        alone, both = os.path.join(w, "build/out"), os.path.join(w, "x.ign")
        self.move()
        for path in (log, both):
            write(self.rig.there(path), "B's\n")
            write(path, "A's\n")
        for m, target in ((log, "two"), (self.rig.there(log), "three")):
            os.unlink(m + ".link")
            os.symlink(target, m + ".link")
        write(alone, "A's alone\n")
        self.assertEqual([], self.plan(back=True)["refused"])
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        before = snapshot(w), snapshot(os.path.join(self.A.config, "jobs"))
        with self.A.here():
            said = cargo.place(OP2)
            self.assertEqual([alone], said["kept"])
            kept = os.path.join(self.A.state, "moves/kept", OP2, "1")
            self.assertEqual(sorted([p, kept + p] for p in (log, log + ".link", both)), sorted(said["aside"]))
            proof = cargo.verify(OP2)
            self.assertTrue(proof["equal"])
            self.assertIn([both, "was changed at both ends: this machine's is kept at " + kept + both], proof["notes"])
            for path in (log, both):
                self.assertEqual((b"B's\n", b"A's\n"), (read(path), read(kept + path)))
            self.assertEqual("two", os.readlink(kept + log + ".link"))
            self.assertEqual(b"A's alone\n", read(alone))
            self.assertEqual([], cargo.take_back(OP2)["aside"])
            self.assertFalse(os.path.exists(kept))
        self.assertEqual(before, (snapshot(w), snapshot(os.path.join(self.A.config, "jobs"))))

    def test_staged_after_the_last_pass_refuses(self):
        w = self.busy()
        self.rig.session(w)
        self.move()
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        with self.A.here():
            git(w, "add", "src/f2.txt")
            before = snapshot(self.A.root)
            with self.assertRaisesRegex(cargo.Refused, "one/index changed here since the last move"):
                cargo.place(OP2)
        self.assertEqual(before, snapshot(self.A.root))

    def test_changed_after_a_placing_was_cut(self):
        w = self.busy()
        self.rig.session(w)
        self.move()
        with self.B.here():
            write(os.path.join(self.rig.there(w), "src/f7.txt"), "B's\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        with self.A.here():
            with mock.patch.object(landing, "do", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                cargo.place(OP2)
            write(os.path.join(w, "src/f7.txt"), "somebody's, in between\n")
            before = snapshot(w)
            with self.assertRaisesRegex(cargo.Refused, "f7.txt changed while"):
                cargo.place(OP2)
        self.assertEqual(before, snapshot(w))

    def test_a_newcomer_between_the_two_renames(self):
        w = self.busy()
        self.rig.session(w)
        self.move()
        with self.B.here():
            write(os.path.join(self.rig.there(w), "src/f7.txt"), "B's\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        target, rename = os.path.join(w, "src/f7.txt"), landing.rename_new

        def cut(a, b):
            if b == target:
                raise KeyboardInterrupt
            rename(a, b)
        with self.A.here():
            with mock.patch.object(landing, "rename_new", cut), self.assertRaises(KeyboardInterrupt):
                cargo.place(OP2)
            write(target, "a newcomer\n")
            said = cargo.take_back(OP2)
            self.assertEqual(b"line 7\n" * 40, read(target))
            self.assertEqual([(target, b"a newcomer\n")], [(p, read(kept)) for p, kept in said["aside"]])

    def test_changed_since(self):
        w = self.busy()
        self.rig.session(w)
        self.copy()
        self.depart()
        write(os.path.join(w, "src/f7.txt"), "late\n")
        os.unlink(os.path.join(w, "src/f8.txt"))
        write(os.path.join(w, "build/late"), "late\n")
        write(self.A.at("home/other/late"), "late\n")
        with self.A.here():
            said = {(r["path"][len(self.A.root) + 1:].replace("repo/.claude/worktrees/one/", ""), r["what"]) for r in
                    cargo.changed_since(OP, [w, self.A.at("home/other")])}
            self.assertEqual([], cargo.changed_since(OP, [os.path.join(self.A.config, "jobs")]))
        self.assertEqual({("src/f7.txt", "changed"), ("src/f8.txt", "deleted"), ("build/late", "made"), ("home/other/late", "changed")}, said)

    def test_index_lock_is_waited_for(self):
        w = self.busy()
        self.rig.session(w)
        self.copy()
        lock = write(self.A.at("repo/.git/worktrees/one/index.lock"), "")
        with mock.patch.object(cargo, "LOCK_WAIT", 0.5), self.assertRaisesRegex(cargo.Refused, "a git command has been at work"):
            self.depart()
        os.utime(lock, (1, 1))
        said = self.depart()
        self.assertIn(lock, [n[0] for n in said["notes"]])
        self.arrive()
        self.assertFalse(os.path.exists(self.rig.there(lock)))

    def test_a_command_goes_on_writing_during_the_last_pass(self):
        w = self.busy()
        self.rig.session(w)
        self.copy()
        run = cargo.Pass.files_of

        def meanwhile(p, units, full=False):
            run(p, units, full)
            write(os.path.join(w, "src/f7.txt"), "written after it was read %s\n" % time.time())
        with mock.patch.object(cargo.Pass, "files_of", meanwhile):
            said = self.depart()
        self.assertIn([w, "is still being written to by a command here"], said["notes"])
        self.arrive()
        self.assertEqual(b"line 7\n" * 40, read(os.path.join(self.rig.there(w), "src/f7.txt")))

    def test_a_commit_during_the_last_pass(self):
        w = self.busy()
        self.rig.session(w)
        self.copy()
        run, once = cargo.Pass.files_of, []

        def meanwhile(p, units, full=False):
            run(p, units, full)
            if not once:
                once.append(1)
                with self.A.here():
                    git(w, "commit", "-qm", "a script commits")
        with mock.patch.object(cargo.Pass, "files_of", meanwhile):
            self.depart()
        self.arrive()
        self.assertEqual(self.git_state(w)[1], self.git_state(self.rig.there(w))[1])

    def test_worktree_in_the_job_folder_and_one_inside_another(self):
        w = self.rig.worktree("outer")
        self.rig.session(w)
        inner, tmp = os.path.join(w, ".claude/worktrees/inner"), os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/wt")
        with self.A.here():
            git(self.A.repo, "worktree", "add", "-q", "-b", "inner", inner)
            git(self.A.repo, "worktree", "add", "-q", "-b", "tmp", tmp)
            write(os.path.join(tmp, "README"), "in tmp\n")
        write(os.path.join(self.rig.folder, SESSION, "subagents", "agent-w.meta.json"), json.dumps({"worktreePath": inner}))
        states = [self.git_state(x) for x in (w, inner, tmp)]
        self.move()
        self.assertEqual(states, [self.git_state(self.rig.there(x)) for x in (w, inner, tmp)])
        self.move(OP2, back=True)
        self.assertEqual(states, [self.git_state(x) for x in (w, inner, tmp)])

    def test_left_out_as_asked(self):
        w = self.busy()
        self.rig.session(self.A.home)
        with self.A.here():
            said = self.plan(options={"with": [w]})
            self.assertEqual([w], [x["path"] for x in said["worktrees"]])
        self.rig.session(w)
        write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/huge/deep/x"), b"0" * 3000)
        write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/small/x"), b"0" * 200)
        huge = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/huge")
        with mock.patch.object(cargo, "LARGE", 1000):
            self.assertEqual([[huge + "/deep", 3000, 1]], [i for i in self.plan()["items"] if i["key"] == "job"][0]["large"])
        said = self.plan(options={"without": [w]})
        self.assertEqual(([], [w]), (said["worktrees"], [x["path"] for x in said["left"]]))
        self.copy(options={"without": [w, huge]})
        self.depart()
        self.arrive()
        self.assertEqual((False, True), (os.path.exists(self.rig.there(huge)), os.path.exists(self.rig.there(os.path.dirname(huge) + "/small/x"))))


class Failures(Case):
    def setUp(self):
        super().setUp()
        self.rig.clones()
        self.w = self.rig.worktree("one")
        with self.A.here():
            write(os.path.join(self.w, "a"), os.urandom(30000))
            git(self.w, "add", "-A")
            git(self.w, "commit", "-qm", "x")
            write(os.path.join(self.w, "README"), "dirty\n")
        self.path = self.rig.session(self.w, extra="".join("%d %s\n" % (i, "%0800d" % (i * 7919)) for i in range(4000)))
        write(os.path.join(self.rig.folder, SESSION, "subagents", "agent-big.jsonl"), os.urandom(3 << 20))

    def test_link_cut_anywhere(self):
        for cut in (10, 3000, 50000, 200000, 1 << 20, 1 << 20):
            with self.assertRaises(cargo.LinkLost):
                self.copy(link=Link(self.B, cut_after=cut))
        self.copy()
        with self.A.here():
            cargo.fence(SESSION, OP)
            with self.assertRaises(cargo.LinkLost):
                cargo.final(SESSION, OP, Link(self.B, cut_after=2000))
            cargo.final(SESSION, OP, Link(self.B))
        self.arrive()
        self.same_tree(self.w, but=[".git"])

    def test_what_arrived_before_the_cut_does_not_go_again(self):
        with self.assertRaises(cargo.LinkLost):
            self.copy(link=Link(self.B, cut_after=2700000))
        self.assertLess(self.copy()["sent"], 1500000)

    def test_records_of_the_source_lost(self):
        self.copy()
        with self.A.here():
            shutil.rmtree(os.path.join(self.A.state, "moves", OP, "cargo"))
        self.assertLess(self.copy()["sent"], 60000)
        self.depart()
        self.arrive()

    def test_cargo_of_the_far_end_lost(self):
        self.copy()
        shutil.rmtree(os.path.join(self.B.state, "moves", OP, "cargo"))
        self.copy()
        self.depart()
        self.arrive()
        self.same_tree(self.w, but=[".git"])

    def test_placing_cut_between_any_two_steps(self):
        self.copy()
        self.depart()
        before = snapshot(self.B.root)
        clean = lambda s: {k: v for k, v in s.items() if not k.startswith("home/.claude/sminos") and "/.git/" not in "/" + k}
        do, total = landing.do, [0]
        with self.B.here():
            stop = 0
            while True:
                left = [stop]

                def cut(op):
                    if not left[0]:
                        raise KeyboardInterrupt
                    left[0] -= 1
                    do(op)
                try:
                    with mock.patch.object(landing, "do", cut):
                        cargo.place(OP)
                except KeyboardInterrupt:
                    pass
                else:
                    break
                if stop % 2:   # taken up and finished, then taken back
                    cargo.place(OP)
                    self.assertEqual([], cargo.verify(OP)["differences"])
                self.assertEqual({"back": True, "aside": []}, cargo.take_back(OP))
                self.assertEqual({"back": False, "aside": []}, cargo.take_back(OP))
                self.assertEqual(clean(before), clean(snapshot(self.B.root)))
                self.assertEqual("", git(self.B.repo, "branch", "--list", "b-one"))
                self.assertEqual(1, len(git(self.B.repo, "worktree", "list").splitlines()))
                self.reseal()
                stop += 1
            total[0] = stop
            self.assertGreater(stop, 5)
            self.assertEqual([], cargo.verify(OP)["differences"])

    def reseal(self):
        """After a move was taken back the next try sends little and stands complete again."""
        with self.A.here():
            said = cargo.final(SESSION, OP, Link(self.B))
        self.assertLess(said["sent"], 80000)

    def test_next_try_goes_on_from_the_last(self):
        first = sum(self.plan()["need"].values())
        self.copy()
        self.depart()
        self.arrive()
        with self.B.here():
            self.assertEqual("", parts.cargo.take_back(OP))   # as a worker calls it
        with self.A.here():
            cargo.unfence(SESSION, OP)
        self.assertLess(sum(self.plan()["need"].values()), first / 10, "the room it has already is not asked for again")
        self.assertLess(self.copy(OP2)["sent"], 120000)
        self.depart(OP2)
        self.arrive(OP2)
        with self.B.here(), self.assertRaises(cargo.Refused):
            cargo.place(OP)

    def test_a_step_that_fails_takes_the_others_back(self):
        self.copy()
        self.depart()
        do = landing.do

        def fails(op):
            if op[0] == "swap" and op[2].endswith(SESSION + ".jsonl"):
                raise OSError(28, "No space left on device")
            do(op)
        with self.B.here():
            with mock.patch.object(landing, "do", fails), self.assertRaisesRegex(cargo.Refused, "nothing was changed"):
                cargo.place(OP)
            self.assertFalse(os.path.exists(self.rig.there(self.w)))
            self.assertFalse(os.path.exists(os.path.join(self.B.config, "jobs", SESSION[:8])))

    def test_a_touched_copy_is_found(self):
        self.copy()
        self.depart()
        self.arrive()
        target = os.path.join(self.rig.there(self.w), "README")
        write(target, "other\n")
        with self.B.here():
            said = cargo.verify(OP)
        self.assertFalse(said["equal"])
        self.assertIn([target, "is not what was sent"], said["differences"])

    def test_cancelled(self):
        n = []
        with self.assertRaises(cargo.Cancelled):
            self.copy(cancelled=lambda: n.append(1) or len(n) > 3)
        self.copy()

    def test_disk_full_is_said(self):
        with mock.patch.dict(self.B.env, {"PYTHONSTARTUP": ""}):
            full = os.path.join(self.B.state, "moves", OP)
            os.makedirs(os.path.dirname(full))
            write(full, "a file where the folder must be")
            with self.assertRaises(cargo.FarError):
                self.copy()

    def test_settling_cut(self):
        self.copy()
        self.depart()
        self.arrive()
        with self.B.here():
            with mock.patch.object(landing, "clear_stage", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                cargo.settle(OP)
            with self.assertRaises(cargo.Refused):
                cargo.take_back(OP)
            cargo.settle(OP)
        with self.A.here():
            cargo.settle(OP)
        self.assertEqual([], self.plan(back=True)["refused"])
        self.assertLess(self.copy(OP2, back=True)["sent"], 120000)

    def test_what_a_start_made_is_kept_and_no_part_of_the_next_try(self):
        self.copy()
        self.depart()
        self.arrive()
        job = os.path.join(self.B.config, "jobs", SESSION[:8])
        write(os.path.join(job, "adopt.json"), "{}")
        write(os.path.join(job, "tmp", "deep", "note"), "changed by the start\n")
        with open(self.rig.there(self.path), "a") as f:
            f.write("a row\n")
        new = write(os.path.join(self.rig.there(self.w), "src/new"), "made by the start\n")
        with self.B.here():
            git(os.path.dirname(new), "add", "a", "../a", check=False)
            said = dict(cargo.take_back(OP)["aside"])
        self.assertEqual({new, os.path.join(job, "tmp/deep/note"), self.rig.there(self.path)}, set(said))
        self.assertEqual(b"made by the start\n", read(said[new]))
        self.assertTrue(read(said[self.rig.there(self.path)]).endswith(b"a row\n"))
        self.assertFalse(os.path.exists(self.rig.there(self.w)))
        with self.A.here():
            cargo.unfence(SESSION, OP)
        self.copy(OP2)
        self.depart(OP2)
        self.arrive(OP2)
        self.assertEqual(["state.json", "tmp"], sorted(os.listdir(job)))
        self.assertEqual(b"work\n", read(os.path.join(job, "tmp", "deep", "note")))

    def test_a_start_wrote_on_files_that_stood_there_already(self):
        """The same conversation lay at B: what the start added to it is off it again."""
        there, agent = self.rig.there(self.path), os.path.join(self.rig.there(self.rig.folder), SESSION, "subagents/agent-a1.jsonl")
        write(there, read(self.path))
        write(agent, read(self.rig.there(agent)))
        self.copy()
        self.depart()
        self.arrive()
        for path in (there, agent):
            with open(path, "a") as f:
                f.write("a row\n")
        with self.B.here():
            self.assertEqual({there, agent}, {p for p, _ in cargo.take_back(OP)["aside"]})
        with self.A.here():
            cargo.unfence(SESSION, OP)
        self.assertEqual((read(self.path), read(self.rig.there(agent))), (read(there), read(agent)))
        self.assertEqual([], self.plan()["refused"])

    def test_a_failed_start_on_the_way_back(self):
        """The session's folder stands there: what the start changed and made in it is out of it again."""
        self.move()
        sub = os.path.join(self.rig.folder, SESSION, "subagents")
        with open(self.rig.there(os.path.join(sub, "agent-big.jsonl")), "a") as f:
            f.write("a row from B\n")
        old = read(os.path.join(sub, "agent-big.jsonl"))
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        write(os.path.join(sub, "agent-a1.meta.json"), '{"changed": 1}')
        write(os.path.join(sub, "agent-new.jsonl"), "x\n")
        with self.A.here():
            said = {os.path.basename(p) for p, _ in cargo.take_back(OP2)["aside"]}
        self.assertEqual({"agent-a1.meta.json", "agent-new.jsonl"}, said)
        self.assertEqual(old, read(os.path.join(sub, "agent-big.jsonl")))
        with self.B.here():
            cargo.unfence(SESSION, OP2)
        self.assertEqual([], self.plan(back=True)["refused"])
        self.move(OP3, back=True)
        self.assertEqual(b"{}", read(os.path.join(sub, "agent-a1.meta.json")))

    def test_taking_back_cut_after_the_starts_work_was_kept(self):
        there = self.rig.there(self.path)
        write(there, read(self.path))
        self.copy()
        self.depart()
        self.arrive()
        with open(there, "a") as f:
            f.write("a row\n")
        salvage = landing.Landing.salvage

        def cut(l, was):
            salvage(l, was)
            raise KeyboardInterrupt
        with self.B.here():
            with mock.patch.object(landing.Landing, "salvage", cut), self.assertRaises(KeyboardInterrupt):
                cargo.take_back(OP)
            with self.assertRaisesRegex(cargo.Refused, "taken back already"):
                cargo.place(OP)
            self.assertEqual([there], [p for p, _ in cargo.take_back(OP)["aside"]])
        with self.A.here():
            cargo.unfence(SESSION, OP)
        self.assertEqual(read(self.path), read(there))

    def test_a_disk_that_stays_full(self):
        self.copy()
        self.depart()
        before, full, do = snapshot(self.B.root), OSError(28, "No space left on device"), landing.do

        def fails(op):
            if op[0] == "swap" and op[2].endswith(SESSION + ".jsonl"):
                patch.start()
                raise full
            do(op)
        patch = mock.patch.object(landing, "write_json", side_effect=full)
        clean = lambda s: {k: v for k, v in s.items() if not k.startswith("home/.claude/sminos") and "/.git/" not in "/" + k}
        with self.B.here():
            with mock.patch.object(landing, "do", fails), self.assertRaisesRegex(cargo.Refused, "not all taken back yet"):
                cargo.place(OP)
            patch.stop()
            self.assertEqual(clean(before), clean(snapshot(self.B.root)))
            self.assertTrue(cargo.take_back(OP)["back"])
        self.reseal()
        self.arrive()

    def test_an_edit_between_the_judging_and_its_step(self):
        """Same size, and its modification time put back: only the change time tells."""
        readme = write(os.path.join(self.w, "src/f1.txt"), "A's\n")
        self.move()
        with self.B.here():
            write(self.rig.there(readme), "B's\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        judge, once = landing.judge, []

        def late(unit, incoming, here):
            out = judge(unit, incoming, here)
            if unit["kind"] == "worktree":
                once.append(os.lstat(readme).st_mtime_ns)
                write(readme, "his\n")
                os.utime(readme, ns=(once[0], once[0]))
            return out
        with self.A.here(), mock.patch.object(landing, "judge", late), self.assertRaisesRegex(cargo.Refused, "f1.txt changed while"):
            cargo.place(OP2)
        self.assertEqual(b"his\n", read(readme))

    def test_something_went_on_writing_to_a_file_moved_aside(self):
        note = write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/run.log"), "started\n")
        self.move()
        write(self.rig.there(note), "B's, longer\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        with open(note, "r+") as left_behind:   # of the same size, and its time put back
            at = os.fstat(left_behind.fileno()).st_mtime_ns
            self.arrive(OP2, back=True)
            left_behind.write("stopped\n")
            left_behind.flush()
            os.utime(left_behind.fileno(), ns=(at, at))
            with self.A.here():
                said = cargo.settle(OP2)
        self.assertEqual([(note, b"stopped\n")], [(p, read(kept)) for p, kept in said["aside"]])

    def test_a_file_moved_aside_is_written_to_before_the_placing_ends(self):
        note = write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/run.log"), "started\n")
        self.move()
        write(self.rig.there(note), "B's, longer\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        do = landing.do
        for cut in (False, True):
            with open(note, "a") as left_behind:
                def late(op):
                    out = do(op)
                    if op[0] == "swap" and op[2] == note:
                        left_behind.write("ended\n")
                        left_behind.flush()
                        if cut:
                            raise KeyboardInterrupt
                    return out
                with self.A.here(), mock.patch.object(landing, "do", late):
                    if cut:
                        self.assertRaises(KeyboardInterrupt, cargo.place, OP2)
                    else:
                        cargo.place(OP2)
                        cargo.take_back(OP2)
                        self.assertEqual(b"started\nended\n", read(note))
                        write(note, "started\n")
            if not cut:
                with self.B.here():
                    cargo.final(SESSION, OP2, Link(self.A))
        self.arrive(OP2, back=True)
        with self.A.here():
            said = cargo.settle(OP2)["aside"]
        self.assertEqual([(note, b"started\nended\n")], [(p, read(kept)) for p, kept in said])

    def test_a_file_the_other_machine_still_writes_is_let_be(self):
        """A command of the first stay goes on at A: its output is neither replaced, taken away nor compared."""
        self.rig.session(self.w)
        tasks = self.A.at("tmp/claude-%d" % os.getuid(), self.rig.slug, SESSION, "tasks")
        paths = [write(os.path.join(tasks, n), "started\n") for n in ("changed.output", "gone.output", "same.output", "made.output")]
        os.unlink(paths[3])
        other = write(os.path.join(tasks, "other.output"), "started\n")
        self.move()
        write(self.rig.there(paths[0]), "B's copy, longer\n")
        os.unlink(self.rig.there(paths[1]))
        write(self.rig.there(paths[3]), "B's\n")
        write(self.rig.there(other), "B's\n")
        writers = [open(p, "a") for p in paths]
        nodes = [os.stat(p).st_ino for p in paths]

        def wrote(what):
            for f in writers:
                f.write(what)
                f.flush()
        self.copy(OP2, back=True)
        wrote("before the stop\n")
        there = [self.rig.there(p) for p in paths]
        with self.B.here():
            cargo.fence(SESSION, OP2)
            cargo.final(SESSION, OP2, Link(self.A), leave=there)
        wrote("after the last pass\n")
        with self.A.here():
            self.assertEqual(([], []), (cargo.place(OP2)["aside"], cargo.verify(OP2)["differences"]))
            wrote("after the placing\n")
            self.assertTrue(cargo.verify(OP2)["equal"])
        self.settle(OP2, back=True)
        wrote("after the commit\n")
        for f in writers:
            f.close()
        self.assertEqual(nodes, [os.stat(p).st_ino for p in paths])
        self.assertTrue(all(read(p).endswith(b"before the stop\nafter the last pass\nafter the placing\nafter the commit\n") for p in paths))
        self.assertEqual(b"B's\n", read(other))
        self.assertEqual([], self.plan()["refused"])
        self.move(OP3)   # and away again: what A has of them comes
        self.assertEqual([read(p) for p in paths], [read(p) for p in there])

    def test_a_file_torn_and_gone(self):
        """Written to while it was read, and gone before it could be read again: no half of it stands for it."""
        text = lambda letter: (b"start " * 20 + letter * ((1 << 20) - 120)) * 2
        path = write(os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/out"), text(b"a"))
        self.copy()
        write(path, text(b"b"))
        grown, met = cargo.Pass.grown, []

        def late(p, f, *args):
            out = grown(p, f, *args)
            if f.name == path:
                met.append(1)
                write(path, text(b"c"))
                os.unlink(path)
            return out
        with mock.patch.object(cargo.Pass, "grown", late):
            self.depart()
        self.assertEqual([1], met)
        self.arrive()
        self.assertFalse(os.path.exists(self.rig.there(path)))

    def test_a_large_file_that_never_holds_still(self):
        versions, pieced = [], cargo.Pass.pieced
        path = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/out")
        again = lambda: versions.append(os.urandom(2 << 20)) or write(path, versions[-1])
        again()
        os.chmod(path, 0o700)
        self.copy()
        again()

        def late(p, f, *args):
            again()
            return pieced(p, f, *args)
        with mock.patch.object(cargo.Pass, "pieced", late):
            try:
                self.depart()
            except cargo.Refused:   # where the filesystem has no way to hold it still
                self.assertNotEqual("darwin", sys.platform)
                return
        self.arrive()
        self.assertTrue(read(self.rig.there(path)) in versions)
        self.assertEqual(0o100700, os.stat(self.rig.there(path)).st_mode)

    def test_a_pass_cut_short_after_the_first(self):
        note = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp/deep/note")
        self.copy()
        write(note, "for a moment\n")
        write(os.path.join(self.w, "big"), os.urandom(2 << 20))
        with self.assertRaises(cargo.LinkLost):
            self.copy(link=Link(self.B, cut_after=1 << 20))
        write(note, "work\n")
        os.unlink(os.path.join(self.w, "big"))
        self.depart()
        self.arrive()
        self.same_tree(self.w, but=[".git"])

    def test_clean_leaves_what_was_not_the_moves(self):
        tmp = os.path.join(self.A.config, "jobs", SESSION[:8], "tmp")
        with self.A.here():
            git(self.A.repo, "worktree", "add", "-q", "-b", "tmp", os.path.join(tmp, "wt"))
        write(os.path.join(tmp, "asked/x"), "stays\n")
        self.copy(options={"without": [os.path.join(tmp, "asked")]})
        self.depart()
        self.arrive()
        self.settle()
        write(os.path.join(tmp, "wt/README"), "later work\n")
        with self.A.here():
            said = cargo.clean(OP)
        self.assertEqual([os.path.dirname(tmp)], [p for p, _ in said["stays"]])
        self.assertEqual((b"later work\n", b"stays\n"), (read(os.path.join(tmp, "wt/README")), read(os.path.join(tmp, "asked/x"))))
        self.assertFalse(os.path.exists(os.path.join(tmp, "deep")))

    def test_clean(self):
        self.copy()
        self.depart()
        self.arrive()
        self.settle()
        with self.A.here():
            said = cargo.clean(OP)
            self.assertEqual({"cleaned": False}, cargo.clean(OP))
        self.assertEqual([], said["stays"])
        self.assertFalse(os.path.exists(os.path.join(self.A.state, "moved", SESSION, OP)))
        self.assertFalse(os.path.exists(os.path.join(self.rig.folder, SESSION)))
        self.assertTrue(os.path.exists(self.w))
        with self.B.here():
            cargo.clean(OP)
        self.assertTrue(os.path.exists(self.rig.there(self.path)))


class Shared(Case):
    """What several sessions, a person or a start have a part in, and what may be removed of it."""

    def setUp(self):
        super().setUp()
        self.rig.clones()
        self.w = self.rig.worktree("one")
        self.path = self.rig.session(self.w)
        self.job = os.path.join(self.A.config, "jobs", SESSION[:8])

    def other(self, session="33333333-2222-4333-8444-555555555555", links=()):
        """Another session at A, in the same folder."""
        write(os.path.join(self.rig.folder, session + ".jsonl"), json.dumps({"type": "user", "cwd": self.A.home, "sessionId": session}) + "\n")
        return session

    def test_another_sessions_move_removes_nothing_of_this_one(self):
        shared = os.path.join(self.A.home, ".local/share/shared")
        for name in ("one", "two"):
            write(os.path.join(shared, name), name)
        self.copy(options={"with": [shared]})
        self.depart()
        self.arrive()
        self.settle()
        os.unlink(os.path.join(shared, "two"))
        other = self.other()
        with self.A.here():
            said = cargo.plan(other, Link(self.B), options={"with": [self.w]})
            self.assertIn("put there by another session's move", " ".join(r["why"] for r in said["refused"]))
            cargo.copy(other, OP2, Link(self.B), options={"with": [shared]})
            cargo.fence(other, OP2)
            cargo.final(other, OP2, Link(self.B))
        self.arrive(OP2)
        self.settle(OP2)
        self.assertEqual(b"two", read(self.rig.there(os.path.join(shared, "two"))))
        with self.B.here():
            for session in (SESSION, other):
                self.assertIn(self.rig.there(shared), cargo.finding.brought(session))
                self.assertIsNone(landing.known_of({"shape": "tree", "path": self.rig.there(shared)}, session))

    def test_all_a_start_made_in_a_new_folder_is_kept(self):
        self.copy()
        self.depart()
        self.arrive()
        job = self.rig.there(self.job)
        wt, log = os.path.join(job, "tmp/wt"), write(os.path.join(job, "build.lock"), "held for good\n")
        with self.B.here():
            git(self.B.repo, "worktree", "add", "-q", "-b", "made", wt)
            write(os.path.join(wt, "new"), "work\n")
            write(os.path.join(job, "adopt.json"), "{}")
            write(os.path.join(job, "run.pid"), "4711\n")
            said = dict(cargo.take_back(OP)["aside"])
            cargo.clean(OP)
            shutil.rmtree(os.path.join(self.B.state, "moves", OP), ignore_errors=True)   # what expires with the journal
            self.assertEqual({wt, log}, set(said))
            self.assertEqual((b"work\n", b"held for good\n"), (read(os.path.join(said[wt], "new")), read(said[log])))
            cargo.clean(OP, kept=True)
            self.assertFalse(os.path.lexists(said[wt]))

    def test_a_folder_two_sessions_left_is_nobodys_to_empty(self):
        shared = os.path.join(self.A.home, ".local/share/shared")
        write(os.path.join(shared, "one"), "one")
        self.copy(options={"with": [shared]})
        self.depart()
        self.arrive()
        self.settle()
        write(os.path.join(shared, "two"), "two")
        other = self.other()
        with self.A.here():
            cargo.copy(other, OP2, Link(self.B), options={"with": [shared]})
            cargo.fence(other, OP2)
            cargo.final(other, OP2, Link(self.B))
        self.arrive(OP2)
        self.settle(OP2)
        os.unlink(self.rig.there(os.path.join(shared, "two")))
        self.move(OP3, back=True)
        self.assertEqual(b"two", read(os.path.join(shared, "two")))

    def test_whatever_a_start_wrote_is_kept(self):
        self.copy()
        self.depart()
        self.arrive()
        job = self.rig.there(self.job)
        made = {write(os.path.join(job, rel), text): text.encode() for rel, text in (
            ("count.txt", "123\n"), ("tmp/deep/answer", "0"), ("tmp/deep/adopt.json-results", "text"), ("tmp/marker", ""))}
        links = os.path.join(job, "tmp/links")
        os.makedirs(links)
        os.symlink("/usr", os.path.join(links, "usr"))
        with self.B.here():
            w = self.rig.there(self.w)
            write(os.path.join(w, "README"), "only ever staged\n")
            git(w, "add", "README")
            git(w, "restore", "--source=HEAD", "--worktree", "README")
            cut = os.path.join(landing.kept_root(OP), "list")
            write(cut, '["half a')   # of a try that was cut
            said = dict(cargo.take_back(OP)["aside"])
        self.assertEqual(made, {p: read(to) for p, to in said.items() if p in made})
        self.assertEqual("/usr", os.readlink(os.path.join(said[links], "usr")))
        self.assertIn(self.rig.there(self.A.at("repo/.git/worktrees/one/index")), said)

    def test_a_branch_somebody_made_meanwhile_is_theirs(self):
        with self.A.here():
            git(self.w, "config", "branch.b-one.merge", "refs/heads/main")
        self.copy()
        self.depart()
        do = landing.do

        def late(op):
            if op[0] == "ref" and op[2] == "refs/heads/b-one":
                git(self.B.repo, "branch", "b-one", op[3])
            if op[0] == "swap":
                raise OSError(5, "no")
            return do(op)
        with self.B.here():
            with mock.patch.object(landing, "do", late), self.assertRaises(cargo.Refused):
                cargo.place(OP)
            self.assertTrue(git(self.B.repo, "branch", "--list", "b-one"))
            git(self.B.repo, "branch", "-D", "b-one")
        with self.A.here():
            cargo.final(SESSION, OP, Link(self.B))
        self.arrive()
        with self.B.here():   # and one the move made that another checkout went on since
            git(self.rig.there(self.w), "checkout", "-q", "--detach")
            git(self.B.repo, "checkout", "-q", "b-one")
            cargo.take_back(OP)
            self.assertEqual("b-one", git(self.B.repo, "rev-parse", "--abbrev-ref", "HEAD"))
            self.assertEqual("refs/heads/main", git(self.B.repo, "config", "branch.b-one.merge"))

    def test_a_left_copy_that_leads_elsewhere_is_not_followed(self):
        self.move()
        folder, elsewhere = os.path.join(self.rig.folder, SESSION), self.A.at("elsewhere")
        os.rename(folder, elsewhere)
        os.symlink(elsewhere, folder)
        before = snapshot(elsewhere)
        with self.A.here():
            said = cargo.clean(OP)
        self.assertIn([folder, "leads to another place now"], said["stays"])
        self.assertEqual(before, snapshot(elsewhere))

    def test_what_may_not_be_read_refuses(self):
        shut = write(os.path.join(self.job, "tmp/shut"), "x")
        write(self.rig.there(shut), "y")   # and what is there cannot be held against it
        os.chmod(shut, 0)
        self.assertEqual([[shut, "may not be read"]], [[r["path"], r["why"]] for r in self.plan()["refused"]])
        os.chmod(shut, 0o600)
        os.unlink(self.rig.there(shut))
        self.copy()
        for path, mode in ((shut, 0o600), (os.path.dirname(shut), 0o700)):
            os.chmod(path, 0)
            with self.assertRaisesRegex(cargo.Refused, path + " may not be read"):
                self.depart()
            os.chmod(path, mode)

    def test_a_plugin_of_the_destination_stays_its_own(self):
        plugin = self.A.at("plugin")
        for name in ("one", "two"):
            write(os.path.join(plugin, name), "A's\n")
        flags = lambda path: json.dumps({"sessionId": SESSION, "cwd": self.w, "respawnFlags": ["--plugin-dir", path]})
        write(os.path.join(self.job, "state.json"), flags(plugin))
        self.move()
        there = self.rig.there(plugin)
        write(os.path.join(self.rig.there(self.job), "state.json"), flags(there))
        write(os.path.join(there, "one"), "B's\n")
        os.unlink(os.path.join(there, "two"))
        before = snapshot(plugin)
        self.assertIn(there, [i["path"] for i in self.plan(back=True)["items"]])
        self.move(OP2, back=True)
        self.assertEqual(before, snapshot(plugin))

    def test_staging_an_empty_file_is_work(self):
        write(os.path.join(self.w, "empty"), "")
        with self.A.here():
            git(self.w, "add", "-N", "empty")
        self.move()
        self.assertEqual([], self.plan(back=True)["refused"])
        with self.A.here():
            git(self.w, "add", "empty")
        self.assertEqual([self.rig.there(self.A.at("repo/.git/worktrees/one/index"))], [r["path"] for r in self.plan(back=True)["refused"]])
        with self.A.here():
            git(self.w, "rm", "-q", "--cached", "empty")
            git(self.w, "add", "-N", "empty")
        self.assertEqual([], self.plan(back=True)["refused"])

    def test_a_commit_draft_is_work(self):
        self.move()
        draft = write(self.A.at("repo/.git/worktrees/one/COMMIT_EDITMSG"), "half a message\n")
        self.assertEqual([self.rig.there(draft)], [r["path"] for r in self.plan(back=True)["refused"]])

    def test_a_row_written_behind_the_fence_is_not_removed(self):
        with open(self.path, "a") as held:
            self.move()
            held.write("a last row\n")
        fenced = os.path.join(self.A.state, "moved", SESSION, OP, "projects", self.rig.slug, SESSION + ".jsonl")
        with self.A.here():
            said = cargo.clean(OP)
        self.assertEqual([[fenced, "was written to after the last pass read it"]], said["stays"])
        self.assertTrue(read(fenced).endswith(b"a last row\n"))

    def test_a_fence_that_cannot_be_looked_through_stays(self):
        self.move()
        shut = os.path.join(self.A.state, "moved", SESSION, OP, "shut")
        write(os.path.join(shut, "x"), "whose?\n")
        os.chmod(shut, 0)
        with self.A.here():
            said = cargo.clean(OP)
        os.chmod(shut, 0o700)
        self.assertEqual([[shut, "could not be looked through"]], said["stays"])
        self.assertTrue(os.path.exists(os.path.join(shut, "x")))

    def test_a_workflows_link_into_the_left_copy_keeps_it(self):
        self.move()
        folder = os.path.join(self.rig.folder, SESSION)
        nested = os.path.join(self.rig.folder, self.other(), "subagents/workflows/w1")
        os.makedirs(nested)
        os.symlink(os.path.join(folder, "subagents/agent-a1.jsonl"), os.path.join(nested, "agent-a1.jsonl"))
        with self.A.here():
            said = cargo.clean(OP)
        self.assertIn([folder, "another session goes on from it"], said["stays"])
        self.assertTrue(os.path.exists(os.path.join(nested, "agent-a1.jsonl")))

    def test_a_file_nobody_can_explain_is_not_equal(self):
        self.move()
        self.copy(OP2, back=True)
        write(os.path.join(self.w, "x.ign"), "ignored, and made here\n")
        self.depart(OP2, back=True)
        with self.A.here():
            cargo.place(OP2)
            self.assertTrue(cargo.verify(OP2)["equal"])
            new = write(os.path.join(self.w, "new"), "from nowhere\n")
            write(os.path.join(self.job, "tmp/deep/note"), "a start's\n")
            said = cargo.verify(OP2)
        self.assertFalse(said["equal"])
        self.assertEqual([new], [p for p, _ in said["outside"]])
        self.assertEqual(2, len(said["differences"]))

    def test_nothing_is_written_beside_the_stage(self):
        outside = self.B.at("outside")
        os.makedirs(outside)
        units = [{"key": "t", "kind": "outside", "shape": "tree", "path": self.B.at("t"), "rule": "own"},
                 {"key": "f", "kind": "outside", "shape": "files", "path": self.B.at("f"), "rule": "own", "only": ["a"]}]
        row = lambda rel: {"files": [[rel, 0o600, 1, 1, wire.blob_id(b"x")]]}
        with self.B.here():
            there = landing.Landing(OP, SESSION, create=True)
            there.units(units)
            for key, rel in (("t", "../../../out"), ("t", "/tmp/smv-out"), ("t", ""), ("f", "b")):
                with self.assertRaises(cargo.FarError):
                    there.put(dict(row(rel), key=key), b"x")
                with self.assertRaises(cargo.FarError):
                    there.open({"key": key, "rel": rel, "rebuild": False})
            there.tree({"key": "t", "dirs": [], "links": [["way", outside]]})
            there.put(dict(row("way/x"), key="t"), b"x")
            there.end()
        self.assertEqual([], os.listdir(outside))

    def test_more_folders_than_files_may_be_open(self):
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
        resource.setrlimit(resource.RLIMIT_NOFILE, (128, hard))
        units = [{"key": "t%d" % n, "kind": "outside", "shape": "tree", "path": self.B.at("t%d" % n), "rule": "own"} for n in range(200)]
        with self.B.here():
            there = landing.Landing(OP, SESSION, create=True)
            there.units(units)
            for rel in ("a", "b"):
                for u in units:
                    there.put({"key": u["key"], "files": [[rel, 0o600, 1, 1, wire.blob_id(b"x")]]}, b"x")
            there.units(units[:-1])
            there.units(units)   # the last one left the copy and came back: what it held is to be sent again
            there.put({"key": "t199", "files": [["c", 0o600, 1, 1, wire.blob_id(b"x")]]}, b"x")
            there.end()
            again = landing.Landing(OP)
            held = {u["key"]: sorted(again.load(u["key"])) for u in units}
        self.assertEqual(["c"], held.pop("t199"))
        self.assertEqual([["a", "b"]], list(map(list, {tuple(v) for v in held.values()})))

    def test_what_a_next_try_took_over_is_not_cleared_with_the_last(self):
        """The daemon's clearing read that the first try's copy is there; before it gets the lock, the next try has it."""
        unit = {"key": "t", "kind": "outside", "shape": "tree", "path": self.B.at("t"), "rule": "own"}
        with self.B.here():
            there = landing.Landing(OP, SESSION, create=True)
            there.units([unit])
            there.put({"key": "t", "files": [["a", 0o600, 1, 1, wire.blob_id(b"x")]]}, b"x")
            there.end()
            lock = landing.held

            def late(op):
                landing.Landing(OP2, SESSION, create=True).end()
                return lock(op)
            with mock.patch.object(landing, "held", late):
                self.assertEqual({"cleaned": False}, cargo.clean(OP))
            there = landing.Landing(OP2)
            self.assertEqual(b"x", read(there.staged(there.meta["units"]["t"], "a")))

    def test_a_folders_permissions_come_back_and_go_again(self):
        deep = os.path.join(self.job, "tmp/deep")
        os.chmod(deep, 0o775)
        mode = lambda path: os.stat(path).st_mode & 0o777
        self.move()
        self.assertEqual(0o775, mode(self.rig.there(deep)))
        os.chmod(self.rig.there(deep), 0o700)
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        self.assertEqual(0o700, mode(deep))
        with self.A.here():
            cargo.take_back(OP2)
        self.assertEqual(0o775, mode(deep))
        with self.B.here():
            cargo.unfence(SESSION, OP2)
        os.chmod(self.job, 0o755)
        os.chmod(deep, 0o711)   # and changed at both ends: it stays as it is here
        self.copy(OP3, back=True)
        self.depart(OP3, back=True)
        self.arrive(OP3, back=True)
        self.assertEqual(0o711, mode(deep))

    def test_permissions_of_the_folder_itself(self):
        mode = lambda path: os.stat(path).st_mode & 0o777
        os.chmod(self.job, 0o755)
        self.move()
        os.chmod(self.rig.there(self.job), 0o700)
        self.move(OP2, back=True)
        self.assertEqual(0o700, mode(self.job))
        self.copy(OP3)
        self.depart(OP3)
        with self.B.here():
            cargo.place(OP3)
            os.chmod(self.rig.there(self.job), 0o750)
            self.assertEqual([[self.rig.there(self.job), "has other permissions"]], cargo.verify(OP3)["differences"])

    def test_a_folder_closed_to_writing_is_updated(self):
        deep, mode = os.path.join(self.job, "tmp/deep"), lambda path: os.stat(path).st_mode & 0o777
        for name in ("gone", "note"):
            write(os.path.join(deep, name), "work\n")
        os.chmod(deep, 0o500)
        self.move()
        os.chmod(self.rig.there(deep), 0o700)
        write(self.rig.there(os.path.join(deep, "note")), "B's\n")
        os.unlink(self.rig.there(os.path.join(deep, "gone")))
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        for back in (True, False):
            self.arrive(OP2, back=True)
            self.assertEqual((0o700, ["note"], b"B's\n"), (mode(deep), os.listdir(deep), read(os.path.join(deep, "note"))))
            if back:
                with self.A.here():
                    cargo.take_back(OP2)
                self.assertEqual((0o500, ["gone", "note"]), (mode(deep), sorted(os.listdir(deep))))
                with self.B.here():
                    cargo.final(SESSION, OP2, Link(self.A))

    def test_a_linked_transcript_out_of_reach_refuses(self):
        old = write(os.path.join(self.A.config, "projects", "-old", OLDER, "subagents", "agent-o.jsonl"), "older\n")
        os.symlink(old, os.path.join(self.rig.folder, SESSION, "subagents", "agent-o.jsonl"))
        self.copy()
        os.chmod(os.path.dirname(old), 0)
        with self.assertRaisesRegex(cargo.Refused, "agent-o.jsonl may not be read"):
            self.depart()
        os.chmod(os.path.dirname(old), 0o700)

    def test_the_older_name_of_the_state_root(self):
        with self.B.here(), mock.patch.dict(os.environ, {"DAEMON_HOME": self.B.at("state")}):
            del os.environ["SMINOS_HOME"]
            write(self.B.at("state/moves/far"), "#!/bin/sh\necho reached $1\n")
            os.chmod(self.B.at("state/moves/far"), 0o755)
            self.assertEqual(self.B.at("state"), wire.state_root())
            self.assertEqual("reached cargo\n", subprocess.run(["sh", "-c", cargo.FAR], capture_output=True, text=True).stdout)


class CannotTell(Case):
    """Absent, there, and nobody could tell are three answers; and what was looked at once is looked at again before it
    is acted on."""

    def setUp(self):
        super().setUp()
        self.rig.clones()
        self.w = self.rig.worktree("one")
        self.path = self.rig.session(self.w)
        self.job = os.path.join(self.A.config, "jobs", SESSION[:8])

    def closed(self, path, *files):
        for name in files:
            write(os.path.join(path, name), "work\n")
        os.chmod(path, 0)
        return path

    def there(self):
        self.copy()
        self.depart()
        self.arrive()

    def flags(self, *flags):
        write(os.path.join(self.job, "state.json"), json.dumps({"sessionId": SESSION, "cwd": self.w, "respawnFlags": list(flags)}))

    def test_taking_back_without_its_records_refuses_and_lets_nothing_go(self):
        self.there()
        d = os.path.join(self.B.state, "moves", OP, "cargo")
        with self.B.here():
            for name in ("place.json", "meta.json"):
                said = read(os.path.join(d, name))
                for damage in ("gone", "cut", "closed"):
                    if damage == "gone":
                        os.unlink(os.path.join(d, name))
                    elif damage == "cut":
                        write(os.path.join(d, name), said[:20])
                    else:
                        os.chmod(os.path.join(d, name), 0)
                    with self.assertRaises(cargo.Refused, msg="%s %s" % (name, damage)):
                        cargo.take_back(OP)
                    if damage != "gone":
                        with self.assertRaises(cargo.Refused):
                            cargo.clean(OP)
                        os.chmod(os.path.join(d, name), 0o600)
                    write(os.path.join(d, name), said)
                self.assertTrue(os.path.exists(self.rig.there(self.path)))
            self.assertTrue(cargo.take_back(OP)["back"])
            self.assertFalse(os.path.exists(self.rig.there(self.path)))

    def test_nothing_began(self):
        with self.B.here():
            os.makedirs(os.path.join(self.B.state, "moves", OP, "cargo"))
            self.assertEqual({"back": False, "aside": []}, cargo.take_back(OP))

    def test_a_link_in_the_place_of_a_folder_is_kept_and_not_followed(self):
        self.there()
        mine = self.B.at("mine")
        write(os.path.join(mine, "deep", "work"), "somebody's\n")
        write(os.path.join(mine, "f"), "somebody's\n")
        spots = [self.rig.there(p) for p in (self.path[:-len(".jsonl")], self.w, self.job)]
        shutil.copytree(spots[2], os.path.join(mine, "job"))   # moved by hand, and a link left there
        os.chmod(mine, 0o711)
        before = snapshot(mine)
        for spot in spots:
            shutil.rmtree(spot)
            os.symlink(mine + "/job" * (spot == spots[2]), spot)
        with self.B.here():
            said = dict(cargo.take_back(OP)["aside"])
        self.assertEqual((before, 0o711), (snapshot(mine), os.stat(mine).st_mode & 0o777))
        self.assertEqual([mine, mine, mine + "/job"], [os.readlink(said[spot]) for spot in spots])
        os.makedirs(os.path.dirname(spots[0]), exist_ok=True)
        os.symlink(mine, spots[0])
        with self.A.here():
            cargo.unfence(SESSION, OP)
        self.assertIn("no folder of its own", " ".join(r["why"] for r in self.plan()["refused"]))

    def test_a_link_in_a_folder_that_stood_there_and_again(self):
        self.there()
        self.settle()
        write(os.path.join(self.rig.there(self.job), "tmp/deep/note"), "worked on at B\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        deep, mine = os.path.join(self.job, "tmp/deep"), self.A.at("mine")
        os.rename(deep, mine)
        os.symlink(mine, deep)
        save = landing.Landing.save
        with self.A.here():
            for cut in (True, False):
                with mock.patch.object(landing.Landing, "save", lambda l, state=None: self.cut() if cut and state == "back" else save(l, state)):
                    try:
                        said = dict(cargo.take_back(OP2)["aside"])
                    except KeyboardInterrupt:
                        pass
        self.assertEqual(mine, os.readlink(said[deep]))
        self.assertEqual((b"work\n", b"worked on at B\n"), (read(os.path.join(deep, "note")), read(os.path.join(mine, "note"))))

    def cut(self):
        raise KeyboardInterrupt

    def test_a_file_changed_at_both_ends_and_by_the_start_too(self):
        self.there()
        self.settle()
        note = os.path.join(self.job, "tmp/deep/note")
        write(self.rig.there(note), "B's\n")
        write(note, "A's\n")
        self.copy(OP2, back=True)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        write(note, "the start's\n")
        save = landing.Landing.save
        with self.A.here():
            with mock.patch.object(landing.Landing, "save", lambda l, state=None: self.cut() if state == "back" else save(l, state)), \
                    self.assertRaises(KeyboardInterrupt):
                cargo.take_back(OP2)
            said = dict(cargo.take_back(OP2)["aside"])
        self.assertEqual((b"A's\n", b"the start's\n"), (read(note), read(said[note])))

    def test_what_came_and_is_gone_or_a_folder_now(self):
        self.there()
        path = self.rig.there(self.path)
        shutil.rmtree(self.rig.there(self.job))
        os.unlink(path)
        write(os.path.join(path, "inside"), "work\n")
        with self.B.here():
            said = dict(cargo.take_back(OP)["aside"])
            self.assertEqual(b"work\n", read(os.path.join(said[path], "inside")))
        with self.A.here():
            cargo.final(SESSION, OP, Link(self.B))
        self.arrive()

    def test_a_link_for_a_folder_of_the_sessions_refuses(self):
        write(self.A.at("elsewhere", "x"), "x")
        os.makedirs(os.path.join(self.A.config, "file-history"), exist_ok=True)
        os.symlink(self.A.at("elsewhere"), os.path.join(self.A.config, "file-history", SESSION))
        self.assertIn("is a link here", " ".join(r["why"] for r in self.plan()["refused"]))

    def test_a_folder_nobody_can_look_through_is_kept_whole(self):
        self.there()
        there, tmp = self.rig.there(self.job), os.path.join(self.rig.there(self.job), "tmp", "deep")
        new = self.closed(os.path.join(there, "closed"), "one", "below/two")
        write(os.path.join(tmp, "three"), "work\n")
        os.chmod(tmp, 0)   # one that came, and was closed since
        with self.B.here():
            said = dict(cargo.take_back(OP)["aside"])
            self.assertEqual(0, os.stat(said[new]).st_mode & 0o777)
            os.chmod(said[new], 0o700)
            self.assertEqual([b"work\n"] * 3, [read(p) for p in (
                os.path.join(said[new], "one"), os.path.join(said[new], "below/two"), said[os.path.join(tmp, "three")])])

    def test_only_a_closed_folder_is_kept_too(self):
        self.there()
        new = self.closed(os.path.join(self.rig.there(self.job), "closed"), "one")
        with self.B.here():
            said = dict(cargo.take_back(OP)["aside"])
            self.assertTrue(os.path.lexists(said[new]))

    def test_what_cannot_be_looked_at_there_refuses(self):
        self.closed(os.path.join(self.rig.there(self.job), "closed"), "one")
        self.assertIn("cannot be looked at there", " ".join(r["why"] for r in self.plan()["refused"]))
        os.chmod(os.path.join(self.rig.there(self.job), "closed"), 0o700)
        shutil.rmtree(self.rig.there(self.job))
        self.there()
        new = self.closed(os.path.join(self.rig.there(self.w), "closed"), "one")
        with self.B.here():
            self.assertIn([new, "cannot be looked at"], cargo.verify(OP)["outside"])
            self.assertIsNone(wire.look_at(os.path.join(self.B.root, "nothing", "here")))
            with self.assertRaises(cargo.Refused):
                wire.lexists(os.path.join(new, "one"))

    def test_a_record_of_who_has_a_part_that_cannot_be_read(self):
        self.there()
        with self.B.here():
            unit = {"shape": "tree", "path": self.rig.there(self.job)}
            write(landing.known_file(unit), "{")
            cargo.settle(OP)
            self.assertIsNone(landing.known_of(unit, SESSION))
            self.assertEqual(["", SESSION], landing.known_of(unit)["sessions"])
            write(landing.known_file(unit) + ".1.tmp", "{")   # a write that was cut
            self.assertEqual([self.rig.there(self.w)], list(cargo.finding.brought(SESSION)))

    def test_a_clone_that_is_newer_or_went_another_way_is_the_same_project(self):
        def on(m, name):
            with m.here():
                write(os.path.join(m.repo, name), "more\n")
                git(m.repo, "add", "-A")
                git(m.repo, "commit", "-qm", name)
                for ref in git(m.repo, "for-each-ref", "--format=%(refname)", "refs/remotes").splitlines():
                    if not ref.endswith("/HEAD"):
                        git(m.repo, "update-ref", ref, "HEAD")
        on(self.B, "newer")
        self.assertEqual([], self.plan()["refused"])
        with self.A.here():
            write(os.path.join(self.w, "new"), os.urandom(200))
            git(self.w, "add", "-A")
            git(self.w, "commit", "-qm", "new")
        on(self.A, "other")   # now no ref of either is a commit the other has
        said = self.plan()
        self.assertEqual([], said["refused"])
        self.assertLess(said["worktrees"][0]["commits_bytes"], 3000)
        with self.B.here():
            git(self.B.repo, "checkout", "-q", "--orphan", "pages")
            git(self.B.repo, "commit", "-qm", "pages")
        self.assertEqual([], self.plan()["refused"])
        self.move()
        self.same_tree(self.w, but=[".git"])

    def test_another_project_in_the_same_place_refuses(self):
        shutil.rmtree(self.B.repo)
        with self.B.here():
            git(self.B.root, "init", "-q", self.B.repo)
            write(os.path.join(self.B.repo, "x"), "another\n")
            git(self.B.repo, "add", "-A")
            git(self.B.repo, "commit", "-qm", "another")
            write(os.path.join(self.B.repo, "README"), "hello\n")
            git(self.B.repo, "add", "-A")
        with self.A.here():
            git(self.A.repo, "tag", "a-file", "HEAD:README")   # a file the two happen to have both
        self.assertIn("no commit in common", " ".join(r["why"] for r in self.plan()["refused"]))

    def test_launch_files_in_either_spelling(self):
        at = lambda name: write(self.A.at("conf", name), "{}")
        beside = write(os.path.join(self.w, "..", "beside.md"), "x")
        self.flags("--settings=" + at("s.json"), "--mcp-config", at("m1.json"), at("m2.json"), "--model", "opus",
                   "--append-system-prompt-file=../beside.md", "--mcp-config={\"mcpServers\": {}}", "--plugin-dir=" + os.path.dirname(at("plug/p.json")))
        self.assertEqual({self.A.at("conf", n) for n in ("s.json", "m1.json", "m2.json", "plug")} | {os.path.realpath(beside)},
                         {i["path"] for i in self.plan()["items"] if i["kind"] == "launch"})

    def test_launch_files_inside_what_comes_anyway(self):
        share = os.path.join(self.A.home, ".local/share/shared")
        self.flags("--settings", write(os.path.join(self.w, "conf/s.json"), "{}"), "--plugin-dir", os.path.join(self.w, "plug"),
                   "--mcp-config", write(os.path.join(share, "m.json"), "{}"))
        write(os.path.join(self.w, "plug", "p.json"), "{}")
        said = self.plan(options={"with": [share]})
        self.assertEqual(([], []), (said["refused"], [i for i in said["items"] if i["kind"] == "launch"]))
        self.assertEqual([share], [i["path"] for i in self.plan(options={"with": [share], "without": [self.w]})["items"] if i["kind"] == "outside"])
        self.copy(options={"with": [share]})
        self.depart()
        self.arrive()
        self.same_tree(self.w, but=[".git"])
        self.same_tree(share)

    def test_a_plugin_folder_and_what_is_named_in_it(self):
        plug = self.A.at("plug")
        settings = write(os.path.join(plug, "s.json"), "{}")
        write(os.path.join(plug, "p.json"), "{}")
        self.flags("--plugin-dir", plug, "--settings", settings)
        write(self.rig.there(settings), "another")
        self.assertEqual([settings], [r["path"] for r in self.plan()["refused"]])
        shutil.rmtree(self.rig.there(plug))
        self.there()
        self.same_tree(plug)

    def test_left_out_of_a_plugin_folder_in_a_worktree(self):
        write(os.path.join(self.w, "plug/large"), "x")
        write(os.path.join(self.w, "plug/p.json"), "{}")
        self.flags("--plugin-dir", os.path.join(self.w, "plug"))
        self.copy(options={"without": [os.path.join(self.w, "plug/large")]})
        self.depart()
        self.arrive()
        self.assertEqual(["p.json"], os.listdir(self.rig.there(os.path.join(self.w, "plug"))))

    def test_a_launch_file_named_by_a_link(self):
        real, link = write(self.A.at("dotfiles/claude/s.json"), "{}"), self.A.at("conf")
        os.symlink("dotfiles/claude", link)
        self.flags("--settings", os.path.join(link, "s.json"))
        self.there()
        self.assertEqual("dotfiles/claude", os.readlink(self.rig.there(link)))
        self.assertEqual(b"{}", read(self.rig.there(real)))

    def test_a_launch_file_does_not_stay_behind_with_its_folder(self):
        share = os.path.join(self.A.home, ".local/share/shared")
        self.flags("--settings", write(os.path.join(share, "s.json"), "{}"))
        write(self.rig.there(os.path.join(share, "s.json")), "another\n")
        self.assertEqual([os.path.join(share, "s.json")], [r["path"] for r in self.plan(options={"with": [share]})["refused"]])

    def test_a_late_conflict_in_a_folder_a_start_needs_still_refuses(self):
        share = self.A.at("shared")
        self.flags("--settings", write(os.path.join(share, "s.json"), "{}"))
        self.copy(options={"with": [share]})
        write(self.rig.there(os.path.join(share, "s.json")), "another")
        with self.assertRaisesRegex(cargo.Refused, "s.json"):
            self.depart()

    def test_results_of_older_sessions_that_no_link_leads_to(self):
        named = [os.path.join(self.A.config, "projects", slug, OLDER, "tool-results", "t9.txt") for slug in ("one-slug", "two-slug")]
        for path in named:
            write(path, path)
        self.rig.session(self.w, extra="".join('{"x": "%s"}\n' % p for p in named + [self.A.at("projects/x/%s/tool-results/no.txt" % OLDER)]))
        self.there()
        for path in named:
            self.assertEqual(path.encode(), read(self.rig.there(path)))

    def test_a_staged_name_that_begins_with_a_colon(self):
        with self.A.here():
            for name in (":notes", ":1 2 3 4"):
                write(os.path.join(self.w, name), name)
            git(self.w, "add", "-A")
        self.there()
        self.same_tree(self.w, but=[".git"])

    def test_taking_a_swap_back_twice(self):
        src, final, before = (self.B.at("swap", n) for n in ("src", "final", "before"))
        write(src, "came")
        write(final, "stood here")
        step = ["swap", src, final, before, wire.mark(wire.look_at(final))]
        landing.do(step)
        os.unlink(final)   # a start did away with it
        for _ in range(2):
            landing.undo(step, self.fail)
            self.assertEqual((b"stood here", False), (read(final), os.path.exists(src)))

    def test_a_branch_checked_out_right_before_its_update(self):
        with self.B.here():
            old = git(self.B.repo, "rev-parse", "HEAD")
            new = git(self.B.repo, "commit-tree", "-m", "x", "-p", old, old + "^{tree}")
            git(self.B.repo, "worktree", "add", "-q", "-b", "taken", self.B.at("elsewhere"))
            step = ["ref", os.path.join(self.B.repo, ".git"), "refs/heads/taken", new, old, "sminos move " + OP, [self.B.at("mine")]]
            with self.assertRaisesRegex(cargo.Refused, "checked out elsewhere"):
                landing.do(step)
            self.assertEqual(old, git(self.B.repo, "rev-parse", "taken"))
            landing.do(step[:6] + [[self.B.at("elsewhere")]])
            self.assertEqual(new, git(self.B.repo, "rev-parse", "taken"))


class AnotherSystem(Case):
    """A Mac at one end and Linux at the other: the temporary folder's two names, file names one of them cannot hold, and
    what was compiled for the other."""

    def setUp(self):
        super().setUp()
        self.rig.one_mac_one_linux()
        self.rig.clones()
        self.w = self.rig.worktree("one")
        self.path = self.rig.session(self.w)

    def why(self, **k):
        return " ".join("%s %s" % (r["path"], r["why"]) for r in self.plan(**k)["refused"])

    def told(self, there, **k):
        """The plan as it would be with another machine there: `there` for each unit, `system` of it."""
        look = cargo.ask_look

        def ask(*a):
            said = look(*a)
            said["system"].update(k)
            for u in said["units"].values():
                u.update(there)
            return said
        with mock.patch.object(cargo, "ask_look", ask):
            return self.plan()

    def test_the_temporary_folder_there_and_back(self):
        a, b = self.A.at("private/tmp"), self.B.at("tmp")
        out = "claude-%d/%s/%s/tasks/b1.output" % (os.getuid(), self.rig.slug, SESSION)
        write(os.path.join(a, out), "one\n")
        write(os.path.join(a, "notes/n"), "one\n")
        with self.A.here():
            git(self.A.repo, "worktree", "add", "-q", "-b", "tmp-one", os.path.join(a, "wt"))
        write(os.path.join(a, "wt", "new"), "one\n")
        with_ = {"with": [self.A.at("tmp/notes"), self.A.at("tmp/wt")]}
        self.assertEqual([], self.plan(options=with_)["refused"])
        self.copy(options=with_)
        self.depart()
        self.arrive()
        self.settle()
        for rel in (out, "notes/n", "wt/new"):
            self.assertEqual(b"one\n", read(os.path.join(b, rel)))
            write(os.path.join(b, rel), "one\ntwo\n")
        with self.B.here():
            self.assertEqual("", git(os.path.join(b, "wt"), "status", "--porcelain", "-uno"))
            git(self.B.repo, "worktree", "add", "-q", "-b", "tmp-two", os.path.join(b, "wt2"))   # git here says /tmp
            with_ = {"with": [os.path.join(b, "wt2")]}
        said = self.plan(back=True, options=with_)
        self.assertEqual([], said["refused"])
        self.assertEqual({self.B.at("private/tmp", n) for n in ("wt", "wt2")}, {w["path"] for w in said["worktrees"]} - {self.rig.there(self.w)})
        self.copy(OP2, back=True, options=with_)
        self.depart(OP2, back=True)
        self.arrive(OP2, back=True)
        self.settle(OP2, back=True)
        for rel in (out, "notes/n", "wt/new"):
            self.assertEqual(b"one\ntwo\n", read(os.path.join(a, rel)))
        with self.A.here():
            self.assertEqual("tmp-two", git(os.path.join(a, "wt2"), "branch", "--show-current"))
        with self.B.here():
            said = cargo.clean(OP2)
        self.assertEqual([], said["stays"])
        self.assertFalse(os.path.exists(os.path.join(b, out)))

    def test_a_machine_without_the_folders_name_refuses(self):
        os.unlink(self.B.at("private/tmp"))
        self.assertIn(self.B.at("tmp") + " is the temporary folder there", self.why())
        self.assertIn("ln -s /tmp /private/tmp", self.plan()["refused"][0]["fix"])

    def test_an_older_sminos_there_refuses_in_words(self):
        call = cargo.Far.call

        def older(far, head, *a, **k):
            said = call(far, head, *a, **k)
            if head["do"] == "look":
                del said["system"]
            return said
        with mock.patch.object(cargo.Far, "call", older), self.assertRaisesRegex(cargo.Refused, "older than this one"):
            self.plan()

    def test_a_session_started_in_the_temporary_folder_refuses(self):
        os.makedirs(self.A.at("private/tmp/work"))
        shutil.rmtree(self.rig.folder)
        self.rig.session(self.A.at("private/tmp/work"))
        self.assertIn("is where the session was started", self.why())

    def test_whether_a_disk_folds_names(self):
        path = write(self.A.at("Case/file"), "x")
        self.assertEqual(os.path.exists(self.A.at("case/FILE")), wire.folds(path))
        self.assertFalse(wire.folds("/"))

    def test_names_the_other_disk_takes_for_one(self):
        why = lambda names, *a: dict(cargo.unnameable({"kind": "job"}, names, *a))
        two = ["a/README", "a/readme", "b", "caf\u00e9", "cafe\u0301", "\udcff"]
        self.assertEqual({"a/readme", "caf\u00e9", "\udcff"}, set(why(two, False, True, "darwin")))
        self.assertEqual({}, why(two, False, False, "linux"))
        self.assertEqual({}, why(two[:3], True, True, "darwin"))
        self.assertEqual({"d/" + "\uac00" * 86}, set(why(["d/" + "\uac00" * 86, "\uac00" * 85], True, False, "linux")))

    def test_a_name_git_spells_otherwise_refuses(self):
        with self.A.here():
            for name in ("Upper", "caf\u00e9"):
                write(os.path.join(self.w, name), "x")
            git(self.w, "add", "-A")
            git(self.w, "commit", "-qm", "names")
            for name, now in (("Upper", "upper"), ("caf\u00e9", "cafe\u0301")):
                os.rename(os.path.join(self.w, name), os.path.join(self.w, "x"))
                os.rename(os.path.join(self.w, "x"), os.path.join(self.w, now))
        with mock.patch.object(cargo, "folds", lambda _: True):
            said = {os.path.basename(r["path"]): r["why"] for r in self.told({"folds": False})["refused"]}
        self.assertEqual({"upper", "cafe\u0301"}, set(said))
        self.assertIn("(Upper)", said["upper"])
        self.assertIn("another Unicode form", said["cafe\u0301"])

    def test_what_was_compiled_is_named_where_the_machines_differ(self):
        at = lambda rel, n=10: write(os.path.join(self.w, "build", rel), "x" * n)
        for rel in (".venv/pyvenv.cfg", ".venv/bin/python", "web/node_modules/a/build/Release/a.node", "web/node_modules/b/index.js",
                    "pure/node_modules/c/index.js", "app/.build/workspace-state.json", "rust/target/.rustc_info.json",
                    "Tool.app/Contents/MacOS/Tool", "web/node_modules/a/.venv/pyvenv.cfg", "esb/node_modules/@esbuild/darwin-arm64/bin/esbuild"):
            at(rel)
        at("rust/target/debug/big", 500)
        self.assertEqual([], self.plan()["compiled"])
        said = self.told({}, cpu="other")
        self.assertEqual("other", said["systems"]["there"]["cpu"])
        self.assertEqual((os.path.join(self.w, "build/rust/target"), "a Rust build", 510), tuple(said["compiled"][0].values()))
        self.assertEqual({".venv", "web/node_modules", "app/.build", "rust/target", "Tool.app", "esb/node_modules"},
                         {os.path.relpath(c["path"], os.path.join(self.w, "build")) for c in said["compiled"]})
        self.assertEqual([{"path": "/v", "what": "a Python environment", "bytes": 0}], cargo.compiled("/v", {"pyvenv.cfg": ("l", "x")}))

    def test_a_disk_that_cannot_hold_a_file_still_is_told(self):
        write(os.path.join(self.w, "log"), "x")
        with mock.patch.object(cargo, "whole_copies", lambda _: False):
            self.assertIn("cannot hold a file still", " ".join(self.plan()["notes"]))
        src, dst = write(self.A.at("c1"), "x" * 5000), self.A.at("c2")
        try:
            wire.clone(src, dst, whole=True)
            could = True
        except OSError:
            could = False
        self.assertEqual(could, wire.whole_copies(self.A.root))


class Wire(unittest.TestCase):
    def test_whoever_waits_for_an_answer_waits_for_what_it_does(self):
        echo = "import sys; sys.path.insert(0, %r); import sminos_move_wire as w\nwhile True:\n" \
               " got = w.read_frame(sys.stdin.buffer)\n if got is None: break\n" \
               " w.write_frame(sys.stdout.buffer, {'n': got[0]['n']}); sys.stdout.buffer.flush()" % os.path.dirname(cargo.__file__)
        far, done = cargo.Far([sys.executable, "-c", echo]), []
        try:
            far.post({"do": "x"}, then=lambda _: (time.sleep(0.6), done.append(1)))
            far.drain()
            self.assertEqual([1], done)
        finally:
            far.close()

    def test_a_connection_that_carries_nothing_one_way(self):
        """The far end lives and waits, and what is written here does not reach it."""
        lives = "import os, sys, threading, time; sys.path.insert(0, %r); import sminos_move_landing as l\nl.ALIVE = 0.05\n" \
                "l.serve(l.io.BufferedReader(l.Heeded(open(%s, 'rb', buffering=0))), sys.stdout.buffer)"
        here = os.path.dirname(cargo.__file__)
        with mock.patch.object(cargo, "STUCK", 0.4):
            far = cargo.Far([sys.executable, "-c", lives % (here, "os.pipe()[0]")])
            try:
                began = time.monotonic()
                with self.assertRaisesRegex(cargo.LinkLost, "carried nothing"):
                    far.post({"do": "put"}, os.urandom(1 << 20), then=lambda _: None)
                    far.drain()
                self.assertLess(time.monotonic() - began, 5)
                self.assertTrue(far.stuck)
            finally:
                far.close()
        far = cargo.Far([sys.executable, "-c", lives % (here, "0")])     # and one that reads is no such thing, however long it is asked nothing
        try:
            with mock.patch.object(cargo, "STUCK", 0.1):
                time.sleep(0.4)
                self.assertEqual(far.call({"do": "hello", "home": "/x"})["v"], wire.V)
        finally:
            far.close()

    def test_a_rename_that_replaces_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a", "b"):
                write(os.path.join(d, name), name)
            with self.assertRaises(FileExistsError):
                wire.rename_new(os.path.join(d, "a"), os.path.join(d, "b"))
            wire.rename_new(os.path.join(d, "a"), os.path.join(d, "c"))
            self.assertEqual((b"b", b"a"), (read(os.path.join(d, "b")), read(os.path.join(d, "c"))))
            with mock.patch.object(wire, "_rename", lambda a, b: errno.ENOTSUP):   # a filesystem without it
                with self.assertRaises(FileExistsError):
                    wire.rename_new(os.path.join(d, "c"), os.path.join(d, "b"))
                wire.rename_new(os.path.join(d, "c"), os.path.join(d, "a"))
            self.assertEqual(["a", "b"], sorted(os.listdir(d)))

    def test_paths_that_leave(self):
        for rel in ("/a", "a/../b", "..", "a//b", "a/", "a\0b"):
            self.assertTrue(wire.bad_rel(rel), rel)
        for rel in ("", "a", "a/b", ".git", "..a/b"):
            self.assertFalse(wire.bad_rel(rel), rel)

    def test_op_names_no_path(self):
        for op in ("", "../x", "a/b", ".."):
            with self.assertRaises(wire.Refused):
                wire.cargo_dir(op)

    def test_a_cut_connection_s_far_end_is_ended_only_where_it_is_surely_that(self):
        """Its pid stands in the lock's file, and may be another process's by the time the next one comes."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "lock")
            code = "import sys, time\nsys.path.insert(0, %r)\nimport sminos_move_wire as w\nk = w.Lock(%r, end_holder=True)\nprint(1, flush=True)\ntime.sleep(60)"
            holder = subprocess.Popen([sys.executable, "-B", "-c", code % (os.path.dirname(wire.__file__), path)], stdout=subprocess.PIPE)
            self.addCleanup(lambda: (holder.kill(), holder.wait(), holder.stdout.close()))
            holder.stdout.readline()
            with open(path) as f:
                noted = f.read()
            for other in (str(holder.pid), noted + "0", "%d " % holder.pid):   # a pid alone, and one that began at another time
                with open(path, "w") as f:
                    f.write(other)
                with self.assertRaises(wire.Refused):
                    wire.Lock(path, end_holder=True, wait=0.3)
                self.assertIsNone(holder.poll())
            with open(path, "w") as f:
                f.write(noted)
            wire.Lock(path, end_holder=True, wait=10).close()
            self.assertEqual(holder.wait(10), -15)


if __name__ == "__main__":
    unittest.main(verbosity=1)
