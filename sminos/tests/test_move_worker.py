#!/usr/bin/env python3
"""A session's move between two machines, as a model (the spec's A7): two sminos homes, `a` and `b`, real worker
processes of sminos_move_worker started by its own `duty`, a stand-in ssh that runs the other home's far script, and
the parts of the move as a small world both share (move_parts_standin.py).

Each scenario runs once with every fault point it passes written down, its workers and far verbs started as in earnest
(the runs after it fork them, which is what makes hundreds of moves a matter of seconds). Then each point is hit once in each way (the
process killed, an error raised, the process paused beyond the lease), the way the link can go and each thing B can
fail at are run too, and the ways the session's process does without any worker (it ends, it comes up late, somebody
else has the session open). After every one of them the same must be true (`Case.judge`): the move ended done or undone,
the session is open where that says and nowhere else, no two were ever open at once, every message was read once and in
order, nothing is owed or held, the asker was told once, and no part was asked what it may never be (`sins`).
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import concurrent.futures
import contextlib
import json
import multiprocessing
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "sminos", "scripts")
TIMES = {"poll": 0.02, "renew": 0.08, "ttl": 0.5, "pass_s": 20, "patience": 0.2, "rest_grace": 2, "settle": 0.05, "write_wait": 0.2, "blind_wait": 0.2,
         "offer_wait": 6, "link_wait": 1.5, "ahead_wait": 2.2, "proof_age": 3, "proof_every": 0.3, "start_wait": 2, "stall_left": 0.1, "launch_wait": 0.2, "launch_limit": 4, "ready_wait": 0.6,
         "ask": 0.15, "ask_max": 0.5, "revive_wait": 2, "live_wait": 1, "again": 0.03, "again_max": 0.2, "silence": 0.02,
         "worker_life": 1.0, "later": 0.1, "slow": 0.5, "hub_wait": 3600, "carry": 2, "far": 10}
os.environ.update(SMINOS_MOVE_TIMES=json.dumps(TIMES), SMINOS_MOVE_NO_SYNC="1", PYTHONDONTWRITEBYTECODE="",
                  SMINOS_MOVE_PARTS=os.path.join(HERE, "move_parts_standin.py"), MODEL_FORKS="")
sys.path[:0] = [SCRIPTS, HERE]
import move_parts_standin as world  # noqa: E402
import sminos_move_carriers as K  # noqa: E402
import sminos_move_journal as J  # noqa: E402
import sminos_move_worker as W  # noqa: E402

AT_ONCE = 6
LIMIT = 8          # a case that has not come to an end by then is one that never does
S = "11111111-2222-4333-8444-555555555555"
PAUSE = TIMES["ttl"] * 1.3
TWO = "open at both ends"
# What another program keeps for the session, on each machine: the carrier that gives it away and takes it in.
CARRIER = """#!/bin/sh
grep -q "$1" "$MODEL_WORLD/carrier-fails" 2>/dev/null && { echo "$1 failed" >&2; exit 1; }
kept="$MODEL_WORLD/${SMINOS_HOME##*/}.kept"
case $1 in export) [ ! -e "$kept" ] || cat "$kept" ;; import) cat > "$kept" ;; esac
"""
SSH = """#!/bin/sh
at=$(cat "$MODEL_WORLD/cut-at" 2>/dev/null) && grep -q "$at" "$MODEL_WORLD"/a/moves/*.json && : > "$MODEL_WORLD/cut"
[ -e "$MODEL_WORLD/cut" ] && exit 255
SMINOS_HOME="$MODEL_WORLD/$1" exec /bin/sh -c "$2"
"""
# name -> (what goes wrong in the world, how the link goes, how it must end). The link: (a state of A's at which it is
# cut, seconds), None never.
SCENARIOS = {
    "clean": ({}, None, "done"),
    "B's engine fails": ({"start": True}, None, "undone"),
    "the stop is refused": ({"stop": True}, None, "undone"),
    "the word is late and the log too": ({"log_lags": True}, ("committed", 1.6), "done"),
    "the hub refuses once": ({"hub_refuses": 1}, None, "done"),
    "called off at rest": ({"cancel": "resting"}, None, "undone"),
}
MORE = {
    "the check says no at once": ({"check": 1}, None, "undone"),
    "the folders changed": ({"dropped": [["/scratch", "a file is in the way"]], "brought": ["/cleared"]}, None, "done"),
    "what another program keeps for it cannot be read": ({"carrier": "export"}, None, "undone"),
    "what another program keeps for it cannot be put in place": ({"carrier": "import"}, None, "undone"),
    "B's disk is full": ({"disk_full": True}, None, "undone"),
    "B's files differ": ({"differs": True}, None, "undone"),
    "B's proof is another conversation": ({"bad_proof": True}, None, "undone"),
    "B's engine starts another session": ({"copy": True}, None, "undone"),
    "B's plugin is missing": ({"no_plugin": True}, None, "undone"),
    "something stays unread": ({"unread": True}, None, "undone"),
    "its last row reaches the disk only once it goes on": ({"unwritten": 1}, None, "done"),
    "its last row never reaches the disk": ({"unwritten": 9}, None, "undone"),
    "an agent of it stands still for long": ({"stalls": 2}, None, "done"),
    "its agents stand still for long each time": ({"stalls": 9}, None, "undone"),
    "its mode is switched as it stops": ({"switched": 1}, None, "done"),
    "its model is not to be had at B once it is to stop": ({"model": True}, None, "undone"),
    "its model is switched as it stops, to one that B does not have": ({"model_late": True}, None, "undone"),
    "its mode is switched as it stops, and B fails": ({"switched": 1, "start": True}, None, "undone"),
    "what the stop found does not read at first": ({"stop_unread": 2}, None, "undone"),
    "the word that it is over does not hold at once": ({"settle_refuses": 2}, None, "done"),
    "B has no way back": ({"no_way_back": True}, None, "done"),
    "A brings it back with other options": ({"start": True, "odd_at_home": 1}, None, "undone"),
    "it moves once more before the stop": ({"moves_on": 1}, None, "done"),
    "it moves whenever it is to be stopped": ({"moves_on": True}, None, "undone"),
    "the stop is refused twice": ({"stop": 1, "seal_over": 1}, None, "done"),
    "the word is late and the log brings it": ({}, ("committed", 1.6), "done"),
    "B fails once after the commit": ({"later": {"start": 1}}, ("committed", 1.2), "done"),
    # B gives the process up at 0.6 s without a word, and what it opens at last is another one.
    "B's second process has other options": ({"later": {"odd_options": 1}}, ("committed", 1.2), "done"),
    "B's files change before its second process": ({"later": {"differs_again": 1}}, ("committed", 1.2), "done"),
    "B's session ends while its agents come up": ({"dies_reviving": 2}, None, "done"),
    "A's session ends while its agents come up": ({"start": True, "dies_reviving": 1}, None, "undone"),
    "B's worker ends in the middle of the start": ({"dies_starting": 1}, None, "done"),
    "B's worker ends in the middle of the start, and it is called off": ({"dies_starting": 1, "cancel": "offered"}, None, None),
    "somebody has the session open at B": ({"stranger": "before"}, None, "undone"),
    "somebody opens the session at B as it lands": ({"stranger": "placed"}, None, "undone"),
    "somebody opens the session at B as it is taken back": ({"stranger": "taking", "start": True}, None, "undone"),
    "a record of the engine's is torn as B takes it back": ({"torn": 2, "start": True}, None, "undone"),
    "B's files differ and its worker ends": ({"differs": True}, None, "undone", "b.call.cargo.verify:kill"),
    "B's second process is stopped as it opens": ({"later": {"start": 1}}, ("committed", 1.2), "done", "b.write.opening.after:kill"),
    "B does not allow its mode": ({"ceiling": True}, None, "undone"),
    "the session is slow to answer": ({"late_hold": 2, "late_state": 4}, None, "done"),
    "what it does cannot be told at first": ({"unseen": 3, "blind": 2}, None, "done"),
    "what it does cannot be told": ({"unseen": True}, None, "undone"),
    "what it does cannot be told once it is held": ({"blind": True}, None, "undone"),
    "the session's bridge is dead": ({"mute": True}, None, "undone"),
    "B's session ends as it opens and the worker with it": ({"dies": 1}, None, "done", "b.call.gate.open:kill"),
    **{"called off at %s" % s: ({"cancel": s}, None, None) for s in J.NEXT[J.SOURCE]},
    **{"the link cut at %s for %ss" % (s, t): ({}, (s, t), None) for s in J.NEXT[J.SOURCE] for t in (0.15, 2.0)},
}


class Case:
    def __init__(self, name, scenario, link, end, fault="", trace=False):
        self.name, self.scenario, self.link, self.end = name, dict(scenario), link, end
        self.fault, self.trace = fault, trace

    def __str__(self):
        return self.name + (" / " + self.fault if self.fault else "")

    def go(self):
        """What is wrong at the end ([] when nothing is), and the fault points passed. A move that did not end in
        time, ended the other way, or never met its fault says as much of a busy machine as of the code: it is run
        again with every time doubled, and is wrong when the last run says so too. What must never be is wrong at once."""
        for scale in (3, 6, 12) if self.trace else (1, 2, 4, 8):
            W.TIMES.update({k: v * scale for k, v in TIMES.items()})
            os.environ["SMINOS_MOVE_TIMES"] = json.dumps(W.TIMES)
            self.scale, self.late = scale, []
            wrong, points = self.once()
            if wrong or not self.late:
                break
        return wrong + self.late + (self.told() if wrong or self.late else []), points

    def once(self):
        self.root = tempfile.mkdtemp(prefix="mv.", dir="/tmp")
        os.environ.update(MODEL_WORLD=self.root, SMINOS_MOVE_SSH=os.path.join(self.root, "ssh"), SMINOS_MOVE_FAULT="",
                          MODEL_FORKS="" if self.trace else "1",
                          SMINOS_MOVE_FAULT_TRACE="")
        try:
            wrong = self.run()
            self.logs = self.read_logs()
            points = []
            if self.trace:
                with open(os.path.join(self.root, "trace")) as f:
                    points = f.read().split()
            if self.fault and not any(os.path.exists(os.path.join(self.root, m, "moves", ".fault-fired")) for m in "ab"):
                self.late.append("the fault never came")
            return wrong, points
        finally:
            self.kill()
            shutil.rmtree(self.root, ignore_errors=True)

    def at(self, machine):
        os.environ["SMINOS_HOME"] = os.path.join(self.root, machine)

    def run(self):
        with open(os.path.join(self.root, "ssh"), "w") as f:
            f.write(SSH)
        os.chmod(f.name, 0o700)
        self.cut = os.path.join(self.root, "cut")
        if self.link:
            with open(self.cut + "-at", "w") as f:
                f.write('"state": "%s"' % self.link[0])
        later = self.scenario.pop("later", None)
        cancel = self.scenario.pop("cancel", None)
        with open(os.path.join(self.root, "a.kept"), "w") as f:
            f.write("what a keeps")
        if "carrier" in self.scenario:
            with open(os.path.join(self.root, "carrier-fails"), "w") as f:
                f.write(self.scenario.pop("carrier"))
        self.scenario["until_cancelled"] = cancel == "resting"
        world.new(self.scenario)
        for m in "ab":
            self.at(m)
            os.makedirs(os.environ["SMINOS_HOME"])
            J.write_far()
            os.makedirs(K.folder())
            with open(os.path.join(K.folder(), "keeper"), "w") as f:
                f.write(CARRIER)
            os.chmod(f.name, 0o700)
        self.at("a")
        self.op = os.urandom(8).hex()
        J.create(self.op, J.SOURCE, session=S, thread="t", alias="worker", project="p", limit=0.5, asker=None,
                 announced=self.scenario.get("brought", []),
                 self={"machine": "a", "ref": "ref-a"}, peer={"machine": "b", "ref": "ref-b", "ssh": "b", "back": "" if self.scenario.get("no_way_back") else "a"})
        os.environ.update(SMINOS_MOVE_FAULT=self.fault and self.fault + (str(PAUSE * self.scale) if self.fault[-1] == "=" else ""),
                          SMINOS_MOVE_FAULT_TRACE=os.path.join(self.root, "trace") if self.trace else "")
        self.pids, cut, until, last = set(), None, time.time() + LIMIT * self.scale, 0
        while time.time() < until:
            state = J.read(self.op)["state"]
            if self.link and cut is None and (state == self.link[0] or os.path.exists(self.cut)):
                open(self.cut, "w").close()
                cut = time.time() + self.link[1] * self.scale
            if cut and time.time() > cut:
                for p in (self.cut + "-at", self.cut):   # looked at each time: an ssh under way may have cut it late
                    if os.path.exists(p):
                        os.unlink(p)
            if cancel == state and state not in ("committed", "done"):   # the verb's process, run again if it was cut
                while subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
                                      "import sminos_move_journal as J; J.say_word(sys.argv[2], 'cancel')",
                                      SCRIPTS, self.op], stderr=subprocess.DEVNULL).returncode:
                    pass
                cancel = None
            if later and state == "committed":
                with world.world() as w:
                    w["scenario"].update(later)
                later = None
            for m in "ab":
                self.at(m)
                self.pids.update(W.duty(print))
                W.tidy(print)
            self.at("a")
            if time.time() - last > 0.05:
                last = time.time()
                with world.world() as w:
                    world.tick(w)
                    if self.scenario.get("stranger") in ("placed", "taking") and w["b"]["proc"] and w["b"]["proc"].get("stranger") \
                            and J.read(self.op)["state"] == "undone":   # B can only wait for them to close it
                        self.waited = getattr(self, "waited", 0) + 1
                        if self.waited > 4:
                            world.sin(w, w["b"]["guard"] and (w["b"]["disk"] is not None or self.scenario["stranger"] == "taking"),
                                      "it was let go of under a process")
                            w["b"]["proc"] = None
            self.reap()
            if self.over():
                with world.world() as w:   # what waited is read now
                    world.tick(w)
                    told = list(w["told"])
                    home = "b" if J.read(self.op)["state"] == "done" else "a"
                    if w[home]["proc"]:
                        world.resumed(w, home)
                ran = []
                for m in "ab":
                    self.at(m)
                    ran += W.duty(print)
                    W.tidy(print)
                self.at("a")
                self.pids.update(ran)
                with world.world() as w:
                    world.tick(w)
                    self.after = ["the session's next process set the move going again"] * bool(ran or w["told"] != told) + \
                        ["the session's next process brought the agents back again"] * bool(w.get("again"))
                return self.judge() + self.after
            time.sleep(0.01)
        self.late.append("it did not end")
        return [w for w in self.judge() if w == TWO]

    def over(self):
        for m in "ab":
            self.at(m)
            for rec in J.records():
                if not J.final(rec) or J.owes(rec):
                    return False
                fd = J.lock(rec["op"])
                if fd is None:
                    return False
                os.close(fd)
        self.at("a")
        return True

    def reap(self):
        while True:
            try:
                pid, _ = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if not pid:
                return
            self.pids.discard(pid)

    def kill(self):
        for pid in getattr(self, "pids", ()):
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        self.reap()

    def judge(self):
        wrong = []

        def must(ok, what):
            if not ok:
                wrong.append(what)
        self.at("a")
        a = J.read(self.op)
        self.at("b")
        b = J.read(self.op)
        self.at("a")
        with world.world(False) as w:
            pass
        done = a["state"] == "done"
        if not (self.end in (None, a["state"]) or self.fault):
            self.late.append("it ended %s" % a["state"])
        must((a["undo"] is None) == done and ("committed" in a["at"]) == done, "two decisions, or none")
        if done:
            with contextlib.suppress(FileNotFoundError), open(os.path.join(self.root, "b.kept")) as f:
                must(f.read() == "what a keeps", "what another program keeps for it is cut")
            must(os.path.exists(os.path.join(self.root, "b.kept")), "what another program keeps for it did not come")
            must(b and b["state"] == "live", "B is %s" % (b and b["state"]))
            must(w["a"]["proc"] is None and w["a"]["fence"] is not None and not w["a"]["records"] and w["away"],
                 "something of the session is still at work at A")
        else:
            must(b is None or b["state"] == "dropped", "B is %s" % (b and b["state"]))
            must((w["b"]["proc"] is None or self.scenario.get("stranger") == "before" and w["b"]["proc"].get("stranger"))
                 and w["b"]["disk"] is None and not w["b"]["records"], "something stayed at B")
            must(w["a"]["fence"] is None and w["a"]["records"] and not w["away"], "A is not whole again")
            must(w["a"]["hold"] is None or w["a"]["hold"]["until"] < time.time() or "resting" not in a["at"],
                 "A is still held")
        here = w["b" if done else "a"]
        must(here["proc"] and here["proc"]["open"], "the session is not open")
        must(here["disk"] == list(range(1, w["sent"] + 1)), "messages read: %s of %d" % (here["disk"], w["sent"]))
        open_ = set()
        for _, m, what in w["events"]:
            if what == "open":
                must(not open_, TWO)
                open_.add(m)
            elif what == "closed":
                open_.discard(m)
        must(not w["sins"], "; ".join(sorted(set(w["sins"]))))
        must(w["b"]["guard"] == done, "the home's mark at B")
        must(w.get("over") == ("b" if done else "a" if "opened" in a["did"] else None), "its next process would bring the agents back again")
        must(not here["proc"] or not here["proc"].get("odd"), "it runs with other options than it stopped with")
        must(w["a"]["held"] is None or done, "sminos still holds it back at A")
        if done and w["scenario"].get("dropped"):
            for path, _ in w["scenario"]["dropped"]:
                must(path in w["told"][-1][2], "the asker was not told what stayed")
            for path in w["scenario"]["brought"]:
                must(path in w["told"][-1][2], "the asker was not told what came after all")
        if "differs_again" in w["scenario"]:
            must("Changed there" in w["told"][-1][2], "nobody was told of the files")
        kinds = ["done" if t[1] == "attention" else t[1] for t in w["told"]]
        must(kinds.count("done" if done else "undone") == 1 and kinds.count("undone" if done else "done") == 0,
             "the asker heard %s" % kinds)
        must(done or a["undo"] and kinds and a["undo"]["why"].rstrip(".") in w["told"][-1][2], "the reason was not told")
        for m in "ab":
            must(not [n for n in os.listdir(os.path.join(self.root, m)) if n == "moved"], "a marker stayed")
        self.why = json.dumps({"events": [e[1:] for e in w["events"]], "told": w["told"], "a": a, "b": b})
        return wrong

    def told(self):
        return [getattr(self, "why", "")] + self.logs

    def read_logs(self):
        out = []
        for m in "ab":
            p = os.path.join(self.root, m, "moves", self.op, "worker.log")
            if os.path.exists(p):
                with open(p) as f:
                    out.append("--- %s\n%s" % (m, f.read()[-1800:]))
        return out


def go(case):
    began = time.time()
    try:
        got = case.go()
        case.took = time.time() - began
        return (case, *got)
    except BaseException as e:  # noqa: BLE001 — a case's own failure is the case's
        import traceback
        return case, ["the case broke: %r\n%s" % (e, traceback.format_exc())], []


def forked(op, fd, start=W.start):
    """W.start by a fork of this process, which has everything imported."""
    if not os.environ["MODEL_FORKS"]:
        return start(op, fd)
    pid = os.fork()
    if pid:
        return pid
    try:
        os.setsid()
        log = os.open(J.files(op, "worker.log"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        keep = os.dup(fd)   # no lock may stay open in a child but this one
        for i, src in ((1, log), (2, log), (W.LOCK_FD, keep)):
            os.dup2(src, i)
        os.closerange(W.LOCK_FD + 1, 256)
        sys.stdout = open(1, "w", closefd=False, buffering=1)
        sys.stderr = open(2, "w", closefd=False, buffering=1)
        W.main([op])
        os._exit(0)
    except BaseException:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    finally:
        os._exit(1)


W.start = forked


class Moves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = concurrent.futures.ProcessPoolExecutor(AT_ONCE, mp_context=multiprocessing.get_context("spawn"))

    @classmethod
    def tearDownClass(cls):
        cls.pool.shutdown()

    def all(self, cases):
        began, got = time.time(), list(self.pool.map(go, cases))
        bad = [(c, w) for c, w, _ in got if w]
        slow = max((c for c, _, _ in got), key=lambda c: getattr(c, "took", 0))
        print("%d moves in %.1f s, the longest %.1f s (%s)" % (
            len(cases), time.time() - began, getattr(slow, "took", 0), slow), file=sys.stderr)
        self.assertTrue(not bad, "\n\n".join("%s: %s" % (c, "\n".join(w)) for c, w in bad[:2]) + "\n\n%d of %d: %s" % (
                                              len(bad), len(cases), [str(c) for c, _ in bad]))
        return got

    def test_1_whatever_goes_wrong(self):
        self.all([Case(n, *s) for n, s in MORE.items()])

    def test_2_a_fault_at_every_point(self):
        traced = self.all([Case(n, *s, trace=True) for n, s in SCENARIOS.items()])
        first = {}
        for case, _, points in traced:
            for p in points:
                # A worker parks on a slow machine in any of them, and in one of them always.
                first.setdefault(p, "the word is late and the log too" if ".park." in p else case.name)
        self.assertEqual(sorted(set(J.points()) - set(first)), [], "points no scenario passes")
        self.all([Case(n, *SCENARIOS[n], fault="%s:%s" % (p, how)) for p, n in sorted(first.items())
                  for how in ("kill", "raise", "pause=")])


class SlowWord(unittest.TestCase):
    """B's word, from a machine that takes long to answer."""

    def proven(self, takes):
        self.asked = 0

        class A:
            rec = {"peer": {"machine": "b"}}
            cancelled = staticmethod(lambda: None)
            judge = staticmethod(lambda proof: "")

            @staticmethod
            def far(verb, timeout):
                time.sleep(takes(self.asked))
                self.asked += 1
                return {"state": "ready", "proof": {"session": S}, "age": 0.0}
        with unittest.mock.patch.dict(W.TIMES, {"poll": 0.01, "proof_age": 0.15, "link_wait": 0.6}):
            return W.Source.await_proof(A)

    def test_an_old_word_is_asked_for_again(self):
        got = self.proven(lambda n: 0.2 if n < 2 else 0)
        self.assertEqual((got["proof"], self.asked), ({"session": S}, 3))

    def test_and_not_for_ever(self):
        with self.assertRaisesRegex(J.Refused, "was old each time it came"):
            self.proven(lambda n: 0.2)
        self.assertLess(self.asked, 9)

    def carries(self, sends, lasts, fails):
        w, n = W.Source.__new__(W.Source), []
        w.j = unittest.mock.Mock(op="0" * 16)

        def one():
            n.append(1)
            time.sleep(lasts)
            w.carried({"sent": sends})
            if len(n) <= fails:
                raise type("LinkLost", (Exception,), {})("gone")
        with unittest.mock.patch.dict(W.TIMES, {"poll": 0, "link_wait": 0.2, "silence": 9}), \
                unittest.mock.patch.object(W.Source, "cancelled", lambda s: None), unittest.mock.patch("builtins.print"), \
                unittest.mock.patch.object(J, "files", lambda *a: "/nowhere/at/all"):
            w.carried_at = time.monotonic()
            w.over("cargo.copy", one)
        return len(n)

    def test_a_copy_that_got_somewhere_goes_on_after_a_lost_link(self):
        self.assertEqual(self.carries(100 << 20, 0.06, 8), 9)
        self.assertEqual(self.carries(5, 0.25, 3), 4)
        with self.assertRaisesRegex(Exception, "gone"):
            self.carries(5, 0.06, 8)

    def test_what_begins_from_nothing_each_time_is_not_made_again_for_ever(self):
        w, asked = W.Source.__new__(W.Source), []
        w.j = unittest.mock.Mock(op="0" * 16, rec={"op": "0" * 16})
        w.cancelled = lambda: None

        def silent():
            asked.append(1)
            time.sleep(0.25)
            raise W.L.NoRoute("gone")
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict(os.environ, {"SMINOS_HOME": d}), \
                unittest.mock.patch.dict(W.TIMES, {"poll": 0.01, "link_wait": 0.2}), unittest.mock.patch("builtins.print"):
            with self.assertRaisesRegex(W.L.NoRoute, "gone"):
                w.over("link.carry", silent, grows=False)
        self.assertEqual(len(asked), 1)

    def test_a_stalled_send_does_not_buy_another_try(self):
        # The second send would succeed, but the first already cost the whole lost-link allowance.
        send = W.L.Link.send

        def stalls(link, *a, **kw):
            if not getattr(stalls, "tried", False):
                stalls.tried = True
                time.sleep(W.TIMES["link_wait"] + 0.05)
                raise W.L.NoRoute("no answer")
            return send(link, *a, **kw)
        with unittest.mock.patch.dict(os.environ), unittest.mock.patch.dict(W.TIMES), \
                unittest.mock.patch.object(W.L.Link, "send", stalls):
            case = Case("stalled send", {}, None, None)
            wrong, _ = case.go()
            self.assertEqual([], wrong)
            undo = json.loads(case.why)["a"]["undo"]
            self.assertIsNotNone(undo)
            self.assertIn("no answer", undo["why"])

    def test_slow_bridge_answers_do_not_lose_the_hold_or_buy_an_agent_more_time(self):
        # The model's scaled-down times cannot answer this one. Two slow questions and one
        # unanswered take over a minute, even though the bridge held the session throughout.
        with unittest.mock.patch.dict(os.environ, {"SMINOS_MOVE_TIMES": ""}):
            source = runpy.run_path(W.__file__)["Source"]
        w = source.__new__(source)
        w.j = unittest.mock.Mock(op="0" * 16, rec={"session": S, "limit": 600, "peer": {"machine": "b"}})
        w.P = unittest.mock.Mock()
        w.say_waits = lambda *a: None
        w.call = unittest.mock.Mock()
        w.P.rest.state.side_effect = [{"at_rest": True, "stall_at": 1_150_000}, {"at_rest": True}]
        with unittest.mock.patch.object(time, "time", return_value=1000) as wall, \
                unittest.mock.patch.object(time, "monotonic", return_value=1000) as mono, \
                unittest.mock.patch("threading.Thread.start"):
            w.hold()
            self.assertTrue(w.at_rest())
            wall.return_value = mono.return_value = 1072
            self.assertIsNone(w.at_rest())
            self.assertTrue(w.stalling, "the first stall deadline still counts")
            self.assertEqual(w.call.call_count, 1, "the hold should not have to start over")
            wall.return_value = mono.return_value = 1185
            with self.assertRaisesRegex(J.Refused, "not renewed in time"):
                w.lease.check()

    def test_a_late_answer_buys_an_agent_no_more_time(self):
        """How long the engine lets a held agent stand still is known from the hold's own answer, before the session has said how it stands."""
        class Late(J.Refused):
            pass
        w = W.Source.__new__(W.Source)
        w.j = unittest.mock.Mock(op="0" * 16, rec={"session": S, "limit": 600, "peer": {"machine": "b"}})
        w.P, w.call = unittest.mock.Mock(), unittest.mock.Mock()
        ends = (time.time() + W.TIMES["stall_left"] + 0.3) * 1000
        w.call.side_effect = [Late("too busy"), {"since": 5, "stall_at": ends}]
        w.P.rest.state.side_effect = Late("too busy")
        with unittest.mock.patch("builtins.print"), unittest.mock.patch("threading.Thread.start"), \
                unittest.mock.patch.object(W.Lease, "check"):
            w.hold()
            self.assertIsNone(w.at_rest())
            self.assertFalse(w.stalling)
            time.sleep(0.4)
            self.assertIsNone(w.at_rest())
            self.assertTrue(w.stalling)
            w.mind_stall({"since": 5, "stall_at": None})
            self.assertEqual(w.stall, ends, "the agent that was ended for it is in no later answer")
            w.mind_stall({"since": 9, "stall_at": None})
            self.assertIsNone(w.stall, "another hold")

    def test_a_hold_not_renewed_in_time_is_taken_again(self):
        """The machine stood still for longer than the hold lasts, while nothing was stopped yet."""
        w, held = W.Source.__new__(W.Source), []
        w.j = unittest.mock.Mock(op="0" * 16)

        def hold():
            held.append(1)
            w.lease = W.Lease(lambda: None)
        w.hold = hold
        hold()
        with unittest.mock.patch.dict(W.TIMES, {"ttl": 0.05}), unittest.mock.patch("builtins.print"):
            self.assertTrue(w.holds_on())
            for _ in range(W.HOLDS - 1):
                time.sleep(0.08)
                self.assertIsNone(w.at_rest())
                self.assertTrue(w.holds_on())
            time.sleep(0.08)
            with self.assertRaisesRegex(J.Refused, "not renewed in time"):
                w.at_rest()
        self.assertEqual(len(held), W.HOLDS)

    def test_a_look_is_as_old_as_its_answer(self):
        ran = []
        aside = W.Aside(lambda: (time.sleep(0.2), ran.append(1)))
        aside.end(0.1)
        self.assertEqual(len(ran), 1, "slow, and fresh")
        time.sleep(0.15)
        aside.end(0.1)
        self.assertEqual(len(ran), 2, "grown old")


if __name__ == "__main__":
    unittest.main(verbosity=2)
