#!/usr/bin/env python3
"""A session's home (sminos_home, sminos_marker, sminos_landing; D6 to D8 of the session move, contract X2): a move's
steps, each cut short anywhere, and what is written to the session meanwhile. The rig is home_rig.py's."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import os
import random
import sys
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from home_rig import DESK, OP, S, Two  # noqa: E402
from test_threads import threads, records  # noqa: E402
import sminos_home as H  # noqa: E402
import sminos_marker as marker  # noqa: E402


class Crash(BaseException):
    """The process ended at once."""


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

    def test_the_channels_it_left_with_are_its_own_until_its_new_home_states_them(self):
        def e(kind, m, seq, home, **more):
            return dict({"session": "s", "thread": "t", "ts": "x", "kind": kind, "writer": m + "/s", "seq": seq,
                         "home": home, "machine": m}, **more)

        def says(*events):
            fold = threads.Fold()
            for x in events:
                (fold.state if x["kind"] == "channels" else fold.add)("s", x)
            return threads.stated_set(fold.stated.get("s"))
        other = "6" + DESK[1:]
        left = [e("joined", "ma", 1, 0), e("channels", "ma", 2, 0, channels=[DESK], op="o"),
                e("moved", "ma", 3, 1, to={"machine": "mb", "ref": "r"}, op=OP)]
        there = [e("joined", "mb", 1, 1), e("joined", "mb", 2, 1)]
        for n in range(3):
            self.assertEqual(says(*left, *there[:n]), (DESK,), n)
        self.assertEqual(says(left[0], left[1], there[0]), (DESK,), "its `moved` not heard")
        self.assertEqual(says(*left, *there, e("channels", "mb", 3, 1, channels=[other], op="o")), (other,))
        self.assertEqual(says(*left, *there, e("channels", "mb", 3, 1, channels=[], op="o")), ())
        self.assertEqual(says(*left, there[0], e("channels", "mb", 2, 1, channels=[other], op="o"),
                              e("joined", "mb", 3, 1)), (), "as without a move: stated again under each `joined`")
        self.assertEqual(says(*left, there[0], e("retired", "mb", 2, 1, reason="ended"),
                              e("joined", "mb", 3, 1)), ())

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


class CutShort(Two):
    """A step of a move ended at any one of its writes, the daemon's passes run over what it left, and the step
    called again: the move comes out as if nothing had happened."""

    WAYS = {"done": ("hold", "stops", "export", "carry", "install", "restarted", "transfer", "arrives", "arrived"),
            "undone": ("hold", "stops", "export", "carry", "install", "uninstall", "retake", "restarted", "release"),
            "missed": ("hold", "stops", "export", "restarted", "release")}
    HERE = ("hold", "export", "transfer", "retake", "release")
    THERE = ("install", "uninstall", "arrives", "arrived")

    def test_a_step_cut_at_any_write_is_finished_when_it_is_called_again(self):
        points = []
        for way in self.WAYS:
            with self.subTest(way=way):
                self.fresh()
                counts = self.run_way(way)
                points += [(way, step, n) for step, most in counts.items() for n in range(1, 2 * most + 1)]
        self.assertGreater(len(points), 80)
        for way, step, n in points:
            with self.subTest(way=way, step=step, write=n):
                self.fresh()
                self.run_way(way, step, n)

    def run_way(self, way, cut=None, at=0):
        """{step: how many writes it makes}; the step `cut` ended before (odd) or after (even) its write."""
        self.begin()
        far = "mb/%s" % uuid.uuid4()
        sent = ["m-%d" % n for n in range(3)]
        for text in sent:
            self.say_to(self.sid, text)
        self.tick()
        self.read(self.sid, 1)
        self.sync()
        counts = {}
        for step in self.WAYS[way]:
            fn = {"hold": lambda: H.hold(self.sid, OP, {"machine": "mb", "ref": "r"}), "stops": self.stops,
                  "carry": self.carry, "restarted": self.restarted,
                  "arrives": lambda: H.arrived(self.sid, OP, mail=False)}.get(step) \
                or (lambda step=step: getattr(H, step)(self.sid, OP))
            with self.on("mb" if step in self.THERE or step == "restarted" and way == "done" else "ma"):
                if step == cut:
                    with contextlib.suppress(Crash), self.writes(at):   # one write less than in the run counted: whole
                        fn()
                    for name in ("mb", "ma"):
                        with self.on(name):
                            self.reconcile()
                            self.tick()
                with self.writes() as count:
                    fn()
                counts[step] = count[0] if step in self.HERE + self.THERE else 0
            if step == "export":
                with self.on("mb"):
                    self.say_to(self.sid, "f-0", writer=far)
                self.say_to(self.sid, "m-3")
                self.sync()
        lives, other = ("mb", "ma") if way == "done" else ("ma", "mb")
        for _ in range(3):
            self.sync()
            for name in (lives, other):
                with self.on(name):
                    self.reconcile()
                    self.tick()
        for name in (lives, other):
            with self.on(name):
                row = self.member(self.sid)
                self.assertEqual((row.machine, row.local, row.state), (lives, name == lives,
                                                                      "idle" if name == lives else row.state))
                self.assertEqual((records.read(self.sid) is not None, threads.stamp(self.sid) == self.tid),
                                 (name == lives,) * 2)
                self.assertEqual(marker.read(self.sid).get("state"),
                                 {"done": {"ma": "away", "mb": "here"}}.get(way, {}).get(name))
        with self.on(lives):
            self.read(self.sid)
            heard = self.heard()
        self.assertEqual([t for t in heard if t[0] == "m"], sent + ["m-3"])
        self.assertEqual([t for t in heard if t[0] == "f"], ["f-0"])
        kinds = [e["kind"] for (_, w), held in self.hub.items() if S.writer_session(w) == self.sid for e in held]
        self.assertEqual((kinds.count("moved"), kinds.count("void")), (1 if way == "done" else 0, 0))
        return counts

    @contextlib.contextmanager
    def writes(self, at=0):
        """Every rename, removal and append of this process counted; with `at`, Crash raised at one of them."""
        count = [0]

        def cut(fn):
            def call(*a, **kw):
                count[0] += 1
                if at == 2 * count[0] - 1:
                    raise Crash
                got = fn(*a, **kw)
                if at == 2 * count[0]:
                    raise Crash
                return got
            return call
        with contextlib.ExitStack() as held:
            for owner, name in ((os, "rename"), (os, "replace"), (os, "unlink"), (S, "_append")):
                held.enter_context(mock.patch.object(owner, name, cut(getattr(owner, name))))
            yield count


class Interleaved(Two):
    """D6 whole: two writers, one on each machine, a session that moves back and forth while they write, its moves
    undone at times, the logs lagging and the engine reading late: each message is read once, each writer's in order."""

    SEEDS = range(int(os.environ.get("HOME_SEEDS", "12")))

    def test_each_message_is_read_once_and_in_its_writers_order(self):
        for seed in self.SEEDS:
            with self.subTest(seed=seed):
                self.fresh()
                self.run_one(random.Random(seed))

    def run_one(self, rnd):
        self.begin()
        self.sync()
        self.lives, self.sent, self.steps, self.n = "ma", {"ma": [], "mb": []}, [], 0
        self.writers = {m: "%s/%s" % (m, uuid.uuid4()) for m in self.env}
        self.moves = rnd.randint(1, 3)
        trace = []
        for _ in range(rnd.randint(40, 90)):
            act = rnd.choice(["send", "send", "up", "down", "tick", "tick", "read", "step", "step"])
            trace.append(act)
            getattr(self, "do_" + act)(rnd)
        while self.steps or self.moves:
            self.do_step(rnd)
        for _ in range(6):
            self.sync()
            with self.on(self.lives):
                self.tick()
                self.read(self.sid)
        with self.on(self.lives):
            heard = self.heard()
        for m, sent in self.sent.items():
            self.assertEqual([t for t in heard if t.startswith("m-%s-" % m)], sent, (m, trace))
        with self.on(self.lives):   # and the hub came to know every move, in its order, refusing nothing
            home = marker.read(self.sid).get("home", 0)
        for m in self.env:
            with self.on(m):
                self.assertEqual((self.member(self.sid).machine, H.untaken()), (self.lives, []), trace)
        self.assertEqual(self.bound.get(self.sid, ("ma", 0)), (self.lives, home), trace)
        self.assertEqual([e for held in self.hub.values() for e in held if e["kind"] == "void"], [], trace)

    def do_send(self, rnd):
        m = rnd.choice(["ma", "mb"])
        self.sent[m].append("m-%s-%d" % (m, len(self.sent[m])))
        with self.on(m):
            self.say_to(self.sid, self.sent[m][-1], writer=self.writers[m])

    def do_up(self, rnd):
        self.up(rnd.choice(["ma", "mb"]), rnd.choice([1, 2, None]))

    def do_down(self, rnd):
        self.down(rnd.choice(["ma", "mb"]), rnd.choice([1, 2, None]))

    def do_tick(self, rnd):
        with self.on(rnd.choice(["ma", "mb"])):
            self.tick()

    def do_read(self, rnd):
        with self.on(self.lives):
            if self.sid in self.inboxes:
                self.read(self.sid, rnd.choice([1, 2, None]))

    def do_step(self, rnd):
        """The next step of the move under way, on the machine it runs at; or the first of another."""
        if not self.steps:
            if not self.moves:
                return
            self.moves -= 1
            self.n += 1
            a, op = self.lives, "op-%d" % self.n
            b = "mb" if a == "ma" else "ma"
            sid = self.sid
            self.steps = [(a, lambda: H.hold(sid, op, {"machine": b, "ref": "r"})), (a, self.stops),
                          (a, lambda: H.export(sid, op))]
            if rnd.random() < 0.35:
                self.steps += [(a, lambda: H.retake(sid, op)), (a, self.restarted), (a, lambda: H.release(sid, op))]
            else:
                self.steps += [(a, lambda: self.carry(op, a, b)), (b, lambda: H.install(sid, op)),
                               (b, self.restarted), (a, lambda: H.transfer(sid, op)),
                               (b, lambda: H.arrived(sid, op, mail=False)), (b, lambda: self.settles(b)),
                               (b, lambda: H.arrived(sid, op))]
        m, step = self.steps.pop(0)
        with self.on(m):
            step()
            if rnd.random() < 0.2 and step not in (self.stops, self.restarted) and len(self.steps) != 1:
                with contextlib.suppress(H.Refused, FileExistsError):
                    step()   # called again after a cut: it answers as it did

    def settles(self, home):
        self.lives = home


if __name__ == "__main__":
    unittest.main()
