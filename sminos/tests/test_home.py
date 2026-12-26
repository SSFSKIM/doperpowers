#!/usr/bin/env python3
"""A session's home (sminos_home, sminos_marker, sminos_landing; D6 to D8 of the session move, contract X2): two
machines as two homes in one process, their logs carried between them by a stand-in that refuses what the hub refuses."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import json
import os
import random
import shutil
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig  # noqa: E402
from test_threads import sminos as S, threads, records  # noqa: E402
import sminos_home as H  # noqa: E402
import sminos_landing as landing  # noqa: E402
import sminos_marker as marker  # noqa: E402

OP = "op-1"


def body(frame):
    """A frame as the engine keeps it of the envelope it was sent in."""
    return frame.partition("\n")[2].rpartition("\n")[0]


class Two(Rig):
    """Machines `ma` (the rig's own) and `mb`, one repository at one path, each with its own homes."""

    def setUp(self):
        super().setUp()
        self.env = {"ma": (os.environ["HOME"], os.environ["SMINOS_HOME"]),
                    "mb": (os.path.join(self.home, "hb"), os.path.join(self.home, "sb"))}
        os.makedirs(os.path.join(self.env["mb"][0], ".claude", "sessions"))
        os.makedirs(self.env["mb"][1])
        self.logs = {}
        self.addCleanup(os.environ.pop, "DAEMON_HOST", None)
        for name in ("mb", "ma"):
            self.at(name)
            self.p = self.logs[name] = self.project_of(self.root)
        self.hub = {}        # writer → [its events, or a tombstone], as the hub holds them
        self.bound = {}      # session → (the machine it is bound to, home)

    def at(self, name):
        os.environ["HOME"], os.environ["SMINOS_HOME"] = self.env[name]
        os.environ["DAEMON_HOST"] = name
        self.here, self.p = name, self.logs.get(name, self.p)
        S.forget_caches()
        S._TINDEX.at = None
        S._TINDEXES.clear()

    @contextlib.contextmanager
    def on(self, name):
        was = self.here
        self.at(name)
        try:
            yield
        finally:
            self.at(was)

    # the hub's stand-in

    def up(self, name, most=None):
        """The machine's own events the hub lacks, `most` of a writer at a time, by the hub's rule: a `joined` or
        `state` of a session bound to another machine is withheld, a `moved` from the one it is bound to binds it."""
        with self.on(name):
            for path in S._store_paths(self.p, "log"):
                events = S._log_file_events(path)
                if not events or not events[0]["writer"].startswith(name + "/"):
                    continue
                w = events[0]["writer"]
                sid = S.writer_session(w)
                if sid and H.upload_waits(self.p, sid):
                    continue
                held = self.hub.setdefault(w, [])
                for e in events[len(held):][:most]:
                    held.append(e if self.takes(name, sid, e) else dict(e, kind="void"))

    def takes(self, name, sid, e):
        home = threads.home_of(e)
        if e["kind"] == "moved":
            at, n = self.bound.get(sid, (name, 0))
            if at != name or home <= n:
                return False
            self.bound[sid] = (e["to"]["machine"], home)
        elif e["kind"] in ("joined", "state", "retired") and sid:
            return self.bound.setdefault(sid, (name, 0))[0] == name
        return True

    def down(self, name, most=None):
        """The other machines' events the hub holds, written into the machine's log, `most` of a writer at a time."""
        with self.on(name):
            for w, held in self.hub.items():
                if w.startswith(name + "/"):
                    continue
                path = S.writer_path(self.p, w)
                have = len(S._log_file_events(path))
                with open(path, "a") as f:
                    for e in held[have:][:most]:
                        f.write(json.dumps(e) + "\n")

    def sync(self):
        for name in self.env:
            self.up(name)
        for name in self.env:
            self.down(name)
        S.forget_caches()

    # a session, as its engine would show it

    def restarted(self, kind="interactive"):
        """Another process of the session, its inbox empty and nothing of it read."""
        if self.sid in self.inboxes:
            os.unlink(self.inboxes.pop(self.sid))
        self.taken[self.sid] = 0
        _, self.proc = self.live(sid=self.sid, inbox=True, kind=kind)

    def got(self):
        """The messages its process holds, by their text, in order."""
        return [m for t in self.inbox(self.sid) for m in t.split("\n") if m.startswith("m-")]

    def read(self, sid, n=None):
        """The session reads the next `n` messages in its inbox: they become rows of its transcript."""
        got = self.inbox(sid)
        at = self.taken.get(sid, 0)
        with open(S.transcript_now(sid), "a") as f:
            for text in got[at:] if n is None else got[at:at + n]:
                f.write(json.dumps({"type": "attachment", "sessionId": sid, "attachment": {
                    "type": "queued_command", "prompt": "envelope", "origin": {"kind": "peer", "body": body(text)}}})
                        + "\n")
                at += 1
        self.taken[sid] = at

    taken = {}

    def say_to(self, sid, text, writer=None, **fields):
        w = writer or S.writer_id(self.sender)
        return S.log_append(self.p, w, "say", **{"from": "peer", "to": [{"session": sid, "alias": "alpha"}],
                                                  "text": text, **fields})

    def begin(self):
        self.taken = {}
        self.sender = str(uuid.uuid4())
        self.sid, self.proc = self.opened(inbox=True)
        self.tid = threads.stamp(self.sid)

    def carry(self, op=OP, src="ma", dst="mb"):
        a, b = (os.path.join(self.env[m][1], "moves", op, "home") for m in (src, dst))
        shutil.copytree(a, b)
        t = os.path.join(".claude", "projects", "p-work", self.sid + ".jsonl")
        os.makedirs(os.path.dirname(os.path.join(self.env[dst][0], t)), exist_ok=True)
        shutil.copy2(os.path.join(self.env[src][0], t), os.path.join(self.env[dst][0], t))

    def heard(self):
        """What the session's conversation holds, by the bodies of its frames, in order."""
        out = []
        with open(S.transcript_now(self.sid)) as f:
            for line in f:
                text = S._delivered_text(json.loads(line))
                out += [m for m in text.split("\n") if m.startswith("m-")]
        return out

    def move(self, op=OP, src="ma", dst="mb"):
        """The whole way, step by step, the session's process stopped here and started there."""
        self.at(src)
        H.hold(self.sid, op, {"machine": dst, "ref": "ref-" + dst})
        self.end(self.proc)
        H.export(self.sid, op)
        self.carry(op, src, dst)
        self.at(dst)
        H.install(self.sid, op)
        self.restarted("bg")
        self.at(src)
        H.transfer(self.sid, op)
        self.at(dst)
        H.arrived(self.sid, op, mail=False)
        H.arrived(self.sid, op)


class Fold(Two):
    def test_a_session_is_where_its_highest_home_says_in_whatever_order_its_events_come(self):
        base = {"session": "s", "thread": "t", "ts": "2026-01-01T00:00:00.000Z"}
        joined = dict(base, kind="joined", writer="ma/s", seq=1, machine="ma")
        ended = dict(base, kind="retired", writer="ma/s", seq=3, reason="ended")
        moved = dict(base, kind="moved", writer="ma/s", seq=2, home=1, to={"machine": "mb", "ref": "r"}, op=OP)
        there = dict(base, kind="joined", writer="mb/s", seq=1, machine="mb", home=1)
        for order in ([joined, moved, there], [there, joined, moved], [joined, there, moved], [moved, joined, there],
                      [joined, moved, ended, there], [joined, there, ended, moved]):
            fold = threads.Fold()
            for e in order:
                fold.add("s", e)
            self.assertEqual((fold.effect["s"]["kind"], fold.effect["s"]["machine"]), ("joined", "mb"), order)

    def test_until_its_new_home_joins_it_a_moved_session_is_a_member_there(self):
        self.begin()
        self.move()
        self.up("ma")
        self.at("ma")
        row = self.member(self.sid)
        self.assertEqual((row.machine, row.local, row.thread), ("mb", False, self.tid))


class Moves(Two):
    def test_a_message_queued_and_not_read_is_owed_at_the_new_home_and_one_read_is_not(self):
        self.begin()
        for n in range(4):
            self.say_to(self.sid, "m-%d" % n)
        self.tick()
        self.assertEqual(len(self.inbox(self.sid)), 4)
        self.read(self.sid, 2)
        self.sync()
        self.move()
        self.sync()
        self.tick()
        self.assertEqual(self.got(), ["m-2", "m-3"])
        self.read(self.sid)
        self.assertEqual(self.heard(), ["m-0", "m-1", "m-2", "m-3"])

    def test_nothing_is_handed_over_or_settled_while_it_is_held(self):
        self.begin()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.say_to(self.sid, "m-0")
        self.tick()
        self.assertEqual(self.inbox(self.sid), [])
        self.assertEqual(len(self.owed_to(self.sid)), 1)
        self.assertEqual(self.attempts(self.sid), {})
        H.release(self.sid, OP)
        self.tick()
        self.assertEqual(len(self.inbox(self.sid)), 1)
        self.assertEqual(marker.read(self.sid), {})

    def test_an_undone_move_owes_what_was_not_read(self):
        self.begin()
        for n in range(3):
            self.say_to(self.sid, "m-%d" % n)
        self.tick()
        self.read(self.sid, 1)
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.end(self.proc)
        H.export(self.sid, OP)
        H.retake(self.sid, OP)
        self.restarted()
        self.tick()
        self.assertEqual(self.inbox(self.sid), [])
        H.release(self.sid, OP)
        self.tick()
        self.assertEqual(self.got(), ["m-1", "m-2"])

    def test_the_source_keeps_nothing_of_it_and_joins_it_no_more(self):
        self.begin()
        self.move()
        self.sync()
        self.at("ma")
        self.assertIsNone(threads.get(self.tid))
        self.assertIsNone(records.read(self.sid))
        self.live(sid=self.sid)   # a process of it started by hand
        self.reconcile()
        self.tick()
        self.assertEqual([e["kind"] for e in self.own(self.sid)][-1], "moved")
        self.assertEqual(self.member(self.sid).machine, "mb")

    def test_moved_back_its_records_are_the_last_ones(self):
        self.begin()
        self.move()
        self.sync()
        records.set_controller(self.sid, "A", since="2026-02-02T00:00:00Z")
        self.say_to(self.sid, "m-0")
        self.tick()
        self.read(self.sid)
        self.move("op-2", "mb", "ma")
        self.sync()
        self.assertEqual(records.read(self.sid)["controller"]["since"], "2026-02-02T00:00:00Z")
        self.assertEqual(threads.stamp(self.sid), self.tid)
        self.tick()
        self.assertEqual(self.inbox(self.sid), [])
        self.assertEqual(marker.read(self.sid)["home"], 2)
        self.assertTrue(self.member(self.sid).local)
        self.at("mb")
        self.assertEqual(self.member(self.sid).machine, "ma")


if __name__ == "__main__":
    unittest.main()
