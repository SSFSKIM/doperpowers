#!/usr/bin/env python3
"""A keyed door's ledger and K2's table (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md: K2 to K5, §3 and §4; M2).

- Reading a call's lines: blank lines skipped, 1 to 50, every line checked before any is applied, one bad line
  refusing the call (exit 2); a session refused (exit 3).
- K2's table, row by row, with a plan and an apply of the test's own: a key absent is planned, begun with its
  intent made durable before the apply, applied and kept; a refusal at the plan kept in one write with no intent;
  a key begun applied again with its stored intent and no plan; a key answered printing what was kept and writing
  nothing; another line under a key begun or answered refused `key-reused`, kept nowhere.
- A line's digest over the part `signed` gives (the words door's G9), the whole line without it.
- What no answer is: an apply or a plan that cannot tell (Unanswered) keeps nothing, leaves the key as it was and
  starts no later line; an Unkept verdict is printed and kept nowhere.
- Standard output: verdict lines alone, each in the door's order, whatever a plan or an apply prints.
- The ledger: mode 0600 in a directory of 0700, each directory made for it synced into its parent; one that cannot be read, is no ledger, or is of a newer `v` refuses
  the call (exit 1) with nothing applied; the lock held by another call refuses it (exit 75); entries older than
  KEPT pruned once a day, begun ones included, and a younger one kept.

Hermetic: SMINOS_HOME temporary, no machine, no log.
Run: python3 -B sminos/tests/test_doors.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sminos", "scripts")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smdoor."))
for var in ("CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "SMINOS_RL10", "MAWS_LANE"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), DAEMON_HOST="testhost")
sys.path.insert(0, SCRIPTS)
import sminos  # noqa: E402
import sminos_doors as doors  # noqa: E402

ORDER = ("v", "key", "act", "verdict", "thing", "reason", "words")
K1 = "11111111-1111-4111-8111-111111111111"
K2 = "22222222-2222-4222-8222-222222222222"
K3 = "33333333-3333-4333-8333-333333333333"
K4 = "44444444-4444-4444-8444-444444444444"


class Killed(BaseException):
    """A process dying at a step: nothing after it runs."""


def line(key, act="poke", thing="a"):
    return {"v": 1, "key": key, "act": act, "thing": thing}


def check(obj, where):
    if not (isinstance(obj, dict) and set(obj) == {"v", "key", "act", "thing"}):
        raise doors.Refused(doors.EXIT_USAGE, "%s: not a line" % where)
    return obj


class Acts:
    """A plan and an apply of the test's own, recording each call: `poke` applies, `refuse` is refused at its plan,
    `vague` cannot tell at its apply, `blind` cannot tell at its plan, `later` is answered and kept nowhere."""

    def __init__(self, door=None):
        self.calls, self.door = [], door
        self.seen_on_disk = None

    def plan(self, ln):
        self.calls.append(("plan", ln["key"]))
        print("a plan's chatter")
        if ln["act"] == "refuse":
            return {"verdict": "refused", "words": "no %s" % ln["thing"]}
        if ln["act"] == "blind":
            raise doors.Unanswered("the plan cannot tell")
        if ln["act"] == "later":
            raise doors.Unkept({"verdict": "refused", "words": "not served yet"})
        return {"made": "id-" + ln["thing"]}

    def apply(self, ln, intent, again):
        self.calls.append(("apply", ln["key"], intent, again))
        print("an apply's chatter")
        if self.door is not None:
            with open(self.door.path) as f:
                self.seen_on_disk = json.load(f)
        if ln["act"] == "vague":
            raise doors.Unanswered("the apply cannot tell")
        return {"verdict": "applied", "thing": intent["made"], "words": "made %s" % ln["thing"]}


class Ledger(unittest.TestCase):
    def setUp(self):
        home = tempfile.mkdtemp(dir=BASE)
        os.environ["SMINOS_HOME"] = home
        self.addCleanup(shutil.rmtree, home, True)
        self.door = doors.Door("test-door")

    def serve(self, lines, acts=None, **kw):
        """One call of the door: (exit, standard output, standard error), the acts' record in acts.calls."""
        acts = acts or Acts()
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                with self.door.held():
                    doors.serve(self.door, lines, acts.plan, acts.apply, ORDER, **kw)
            except doors.Refused as e:
                code = e.code
                sys.stderr.write(e.message + "\n")
        return code, out.getvalue(), err.getvalue()

    def ledger(self):
        with open(self.door.path) as f:
            return json.load(f)

    def raw(self):
        with open(self.door.path, "rb") as f:
            return f.read()

    def verdicts(self, out):
        return [json.loads(x) for x in out.splitlines()]


class Reading(unittest.TestCase):
    def test_lines_are_read_whole_before_any_is_applied(self):
        raw = (json.dumps(line(K1)) + "\n\n  \n" + json.dumps(line(K2)) + "\n").encode()
        self.assertEqual([x["key"] for x in doors.read_lines(raw, check)], [K1, K2], "blank lines skipped")
        for why, raw in {"no line": b"\n \n", "not UTF-8": b"\xff\n", "not JSON": b"{\n",
                         "NaN": b'{"v": NaN}\n', "51 lines": ("%s\n" % json.dumps(line(K1))).encode() * 51,
                         "one bad line among good": (json.dumps(line(K1)) + "\n[]\n").encode()}.items():
            with self.subTest(why), self.assertRaises(doors.Refused) as got:
                doors.read_lines(raw, check)
            self.assertEqual(got.exception.code, doors.EXIT_USAGE)
        self.assertEqual(len(doors.read_lines(("%s\n" % json.dumps(line(K1))).encode() * 50, check)), 50)

    def test_a_digest_is_the_sha256_of_the_canonical_json(self):
        ln = {"key": K1, "v": 1, "name": "café"}
        canonical = json.dumps(ln, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertEqual(doors.digest(ln), hashlib.sha256(canonical).hexdigest())
        self.assertEqual(doors.digest(ln), doors.digest(dict(reversed(list(ln.items())))))

    def test_a_session_is_refused_and_nothing_else_of_the_caller(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": K1}), \
                self.assertRaises(doors.Refused) as got:
            doors.refuse_session("not from a session")
        self.assertEqual((got.exception.code, got.exception.message), (doors.EXIT_REFUSED, "not from a session"))
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.assertIsNone(doors.refuse_session("not from a session"))


class Table(Ledger):
    def test_a_key_absent_is_planned_begun_durably_applied_and_kept(self):
        acts = Acts(self.door)
        code, out, err = self.serve([line(K1)], acts)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, '{"v":1,"key":"%s","act":"poke","verdict":"applied","thing":"id-a","words":"made a"}\n'
                         % K1, "verdict lines alone, in the door's order")
        self.assertIn("a plan's chatter", err)
        self.assertIn("an apply's chatter", err)
        self.assertEqual([c[0] for c in acts.calls], ["plan", "apply"])
        self.assertEqual(acts.calls[1][2:], ({"made": "id-a"}, False))
        on_disk = acts.seen_on_disk["keys"][K1]
        self.assertEqual((on_disk["intent"], "verdict" in on_disk), ({"made": "id-a"}, False),
                         "the intent was on disk before the apply, and no verdict")
        kept = self.ledger()
        self.assertEqual((kept["v"], kept["door"]), (1, "test-door"))
        entry = kept["keys"][K1]
        self.assertEqual(entry["digest"], doors.digest(line(K1)))
        self.assertEqual(entry["intent"], {"made": "id-a"})
        self.assertEqual(entry["verdict"], json.loads(out))

    def test_a_key_answered_prints_what_was_kept_and_writes_nothing(self):
        self.serve([line(K1)])
        before = self.raw()
        acts = Acts()
        code, out, _ = self.serve([line(K1)], acts)
        self.assertEqual((code, acts.calls), (0, []))
        self.assertEqual(self.verdicts(out), [self.ledger()["keys"][K1]["verdict"]])
        self.assertEqual(self.raw(), before)

    def test_a_refusal_at_the_plan_is_kept_in_one_write_with_no_intent(self):
        acts = Acts()
        with mock.patch.object(doors.Door, "_write", autospec=True, side_effect=doors.Door._write) as wrote:
            code, out, _ = self.serve([line(K1, "refuse")], acts)
        self.assertEqual((code, [c[0] for c in acts.calls], wrote.call_count), (0, ["plan"], 1))
        self.assertEqual(self.verdicts(out), [{"v": 1, "key": K1, "act": "refuse", "verdict": "refused",
                                               "words": "no a"}])
        entry = self.ledger()["keys"][K1]
        self.assertNotIn("intent", entry)
        self.assertEqual(entry["verdict"]["verdict"], "refused")

    def test_a_key_begun_is_applied_again_with_its_stored_intent_and_no_plan(self):
        with mock.patch.object(doors.Door, "keep", side_effect=Killed), self.assertRaises(Killed):
            self.serve([line(K1)])
        entry = self.ledger()["keys"][K1]
        self.assertEqual((entry["intent"], "verdict" in entry), ({"made": "id-a"}, False), "begun")
        acts = Acts()
        code, out, _ = self.serve([line(K1)], acts)
        self.assertEqual(code, 0)
        self.assertEqual(acts.calls, [("apply", K1, {"made": "id-a"}, True)])
        self.assertEqual(self.verdicts(out)[0]["verdict"], "applied")
        self.assertEqual(self.ledger()["keys"][K1]["verdict"], self.verdicts(out)[0])

    def test_another_line_under_a_key_begun_or_answered_is_key_reused_and_kept_nowhere(self):
        with mock.patch.object(doors.Door, "keep", side_effect=Killed), self.assertRaises(Killed):
            self.serve([line(K1)])
        self.serve([line(K2)])
        for key, state in ((K1, "begun"), (K2, "answered")):
            with self.subTest(state):
                before, acts = self.raw(), Acts()
                code, out, _ = self.serve([line(key, thing="b")], acts)
                self.assertEqual((code, acts.calls), (0, []))
                [v] = self.verdicts(out)
                self.assertEqual({k: v[k] for k in ("verdict", "reason")}, {"verdict": "refused",
                                                                          "reason": "key-reused"})
                self.assertEqual(list(v), ["v", "key", "act", "verdict", "reason", "words"])
                self.assertEqual(self.raw(), before)

    def test_a_line_that_cannot_be_told_keeps_nothing_and_starts_no_later_line(self):
        acts = Acts()
        code, out, err = self.serve([line(K1), line(K2, "vague"), line(K3)], acts)
        self.assertEqual(code, doors.EXIT_FAIL)
        self.assertEqual([v["key"] for v in self.verdicts(out)], [K1], "the line before it stays answered")
        self.assertIn("the apply cannot tell", err)
        self.assertNotIn(K3, [c[1] for c in acts.calls], "the line after it is not started")
        kept = self.ledger()["keys"]
        self.assertEqual(("verdict" in kept[K2], K3 in kept), (False, False), "K2 left begun, K3 absent")
        code, _, _ = self.serve([line(K3, "blind")])
        self.assertEqual(code, doors.EXIT_FAIL)
        self.assertNotIn(K3, self.ledger()["keys"], "a plan that cannot tell leaves the key absent")

    def test_signed_gives_the_part_of_a_line_its_digest_covers(self):
        """G9 of the words gate: a door whose lines carry what the machine adds around the signed line (`signed`)
        keys its digest to the signed part alone; with no `signed` the digest is the whole line's, as before."""
        def signed(ln):
            return {k: v for k, v in ln.items() if k != "added"}
        first = dict(line(K1), added="one encoding")
        self.serve([first], signed=signed)
        self.assertEqual(self.ledger()["keys"][K1]["digest"], doors.digest(line(K1)), "the signed part's digest")
        before, acts = self.raw(), Acts()
        code, out, _ = self.serve([dict(line(K1), added="another encoding")], acts, signed=signed)
        self.assertEqual((code, acts.calls), (0, []))
        self.assertEqual(self.verdicts(out)[0]["verdict"], "applied", "the kept verdict, not key-reused")
        self.assertEqual(self.raw(), before)
        code, out, _ = self.serve([dict(line(K1, thing="b"), added="one encoding")], acts, signed=signed)
        self.assertEqual(self.verdicts(out)[0]["reason"], "key-reused", "a signed field changed")
        self.serve([dict(line(K2), added="x")])
        self.assertEqual(self.ledger()["keys"][K2]["digest"], doors.digest(dict(line(K2), added="x")),
                         "no `signed`: the whole line")

    def test_an_unkept_verdict_is_printed_and_kept_nowhere(self):
        code, out, _ = self.serve([line(K1, "later")])
        self.assertEqual(code, 0)
        self.assertEqual(self.verdicts(out), [{"v": 1, "key": K1, "act": "later", "verdict": "refused",
                                               "words": "not served yet"}])
        self.assertFalse(os.path.exists(self.door.path), "nothing written")


class TheFile(Ledger):
    def test_modes(self):
        self.serve([line(K1)])
        self.assertEqual(os.stat(self.door.path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(self.door.path)).st_mode & 0o777, 0o700)
        self.assertEqual(os.path.dirname(os.path.dirname(self.door.path)),
                         os.path.join(os.environ["SMINOS_HOME"], "doors"))

    def test_the_first_write_syncs_each_directory_it_made_into_its_parent(self):
        synced, real_open, real_fsync, fds = [], os.open, os.fsync, {}

        def opened(path, flags, *a, **k):
            fd = real_open(path, flags, *a, **k)
            fds[fd] = os.fspath(path)
            return fd

        def fsync(fd):
            synced.append(fds.get(fd))
            return real_fsync(fd)
        with mock.patch.object(os, "open", opened), mock.patch.object(os, "fsync", fsync):
            self.serve([line(K1)])
        home, doors_dir = os.environ["SMINOS_HOME"], os.path.dirname(self.door.dir)
        self.assertIn(home, synced, "doors/ synced into the home")
        self.assertIn(doors_dir, synced, "doors/<door>/ synced into doors/")
        self.assertIn(self.door.dir, synced, "the ledger synced into doors/<door>/")
        synced.clear()
        with mock.patch.object(os, "open", opened), mock.patch.object(os, "fsync", fsync):
            self.serve([line(K2)])
        self.assertNotIn(home, synced, "a directory already there is not synced again")

    def test_a_state_root_that_is_not_there_yet_is_made_with_the_doors_directories(self):
        """A first call on a machine whose state root no migration has made yet (the reviewer's repro: a pin naming
        an unknown channel, whose refusal is kept)."""
        root = os.path.join(os.environ["SMINOS_HOME"], "fresh", "root")
        with mock.patch.dict(os.environ, {"SMINOS_HOME": root}):
            self.door = doors.Door("test-door")
            code, out, err = self.serve([line(K1, "refuse")])
            self.assertEqual((code, json.loads(out)["verdict"]), (0, "refused"), err)
            self.assertEqual(self.ledger()["keys"][K1]["verdict"]["words"], "no a", "the refusal kept")
            self.assertEqual(os.stat(self.door.dir).st_mode & 0o777, 0o700)

    def test_a_relative_state_root_that_is_not_there_yet_is_made(self):
        """A relative SMINOS_HOME, missing from its top down, as sminos.root() takes it."""
        base = os.path.join(os.environ["SMINOS_HOME"], "cwd")
        os.makedirs(base)
        here = os.getcwd()
        os.chdir(base)
        try:
            with mock.patch.dict(os.environ, {"SMINOS_HOME": os.path.join("relative", "missing")}):
                self.door = doors.Door("test-door")
                code, out, err = self.serve([line(K1, "refuse")])
                self.assertEqual((code, json.loads(out)["verdict"]), (0, "refused"), err)
                self.assertTrue(os.path.isfile(os.path.join(base, "relative", "missing", "doors", "test-door",
                                                            "ledger.json")))
        finally:
            os.chdir(here)

    def test_a_ledger_that_cannot_be_read_or_is_newer_refuses_the_call(self):
        self.serve([line(K1)])
        good = self.raw()
        cases = {"no JSON": b"{", "no ledger": b"[]", "another door's": json.dumps(
                 {"v": 1, "door": "other", "keys": {}}).encode(), "of v 2": json.dumps(
                 {"v": 2, "door": "test-door", "keys": {}}).encode(), "unreadable": None}
        for why, data in cases.items():
            with self.subTest(why):
                with open(self.door.path, "wb") as f:
                    f.write(good if data is None else data)
                if data is None:
                    os.chmod(self.door.path, 0)
                acts = Acts()
                code, out, err = self.serve([line(K2)], acts)
                os.chmod(self.door.path, 0o600)
                self.assertEqual((code, out, acts.calls), (doors.EXIT_FAIL, "", []), err)
                if why == "of v 2":
                    self.assertIn("update the sminos plugin", err)

    def test_a_second_call_while_the_lock_is_held_exits_75(self):
        os.makedirs(os.path.dirname(self.door.path), exist_ok=True)
        with open(os.path.join(os.path.dirname(self.door.path), ".lock"), "a") as held:
            import fcntl
            fcntl.flock(held, fcntl.LOCK_EX)
            with mock.patch.object(doors, "LOCK_WAIT", 0.1):
                acts = Acts()
                code, out, _ = self.serve([line(K1)], acts)
        self.assertEqual((code, out, acts.calls), (doors.EXIT_BUSY, "", []))

    def test_a_verbs_own_lock_busy_inside_an_apply_is_no_busy_door(self):
        """LockBusy from inside an apply is the act's failure, never the door's lock not had (exit 75)."""
        acts = Acts()
        with mock.patch.object(acts, "apply", side_effect=sminos.LockBusy()), self.assertRaises(sminos.LockBusy):
            self.serve([line(K1)], acts)

    def test_entries_older_than_kept_are_pruned_once_a_day_and_younger_ones_kept(self):
        now = 1_800_000_000.0
        with mock.patch.object(doors, "clock", return_value=now - doors.KEPT - 60):
            with mock.patch.object(doors.Door, "keep", side_effect=Killed), self.assertRaises(Killed):
                self.serve([line(K1)])                 # old, begun
            self.serve([line(K2)])                     # old, answered
        with mock.patch.object(doors, "clock", return_value=now - doors.KEPT + 3600):
            self.serve([line(K3)])                     # younger than KEPT at `now`, answered
            with mock.patch.object(doors.Door, "keep", side_effect=Killed), self.assertRaises(Killed):
                self.serve([line(K4)])                 # younger, begun
        state = self.ledger()
        state["pruned"] = doors.stamp(now - 86400 - 1)
        with open(self.door.path, "w") as f:
            json.dump(state, f)
        with mock.patch.object(doors, "clock", return_value=now):
            with self.door.held():
                pass
        state = self.ledger()
        self.assertEqual(sorted(state["keys"]), [K3, K4])
        self.assertEqual(state["pruned"], doors.stamp(now))
        with mock.patch.object(doors, "clock", return_value=now + 3600):
            before = self.raw()
            with self.door.held():
                pass
            self.assertEqual(self.raw(), before, "pruned at most once a day")


if __name__ == "__main__":
    unittest.main()
