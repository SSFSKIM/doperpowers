#!/usr/bin/env python3
"""`sminos channel act`'s set 2: `add`, `remove` and `create` bound to the thread's session as the page drew it
(the line's `session`), as `retire` is, through the door's write and the request's carrying alike, and every
refusal of a moved session said in the line's own ids (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1; the door's module docstring).

- For each of the three acts: the thread's current session applies as before (a refilled seat's new one); a seat
  refilled by another session before the line is refused in NOT_CURRENT's words, which name nothing of the new
  occupant, nothing written, and the same key again answers the same refusal; a line with no `session` is the
  call's refusal (exit 2), kept nowhere. A thread of another machine is held to the session its row names. A retire
  refused under the verb's locks for a session that moved meanwhile says the same words.
- The late check: a refill staged after the door's own early check and before the request's append (for `add` and
  `remove` just before it; for `create` after the registration) is refused there, nothing appended, and a
  `create` leaves its channel registered with no member; a refill between a create's plan and its apply registers
  nothing. The request is appended under both thread stores' locks, and the carrying after it still runs.
- The deferred carry: an `add` and a `create` whose request is left `pending`, the seat then refilled and the pass
  run, place nothing; the request is refused `bound` (channel show's state), and a key whose `pending` was never
  kept answers `refused`. A request written any other way, unbound, is carried for the thread's new session as
  before.
- Recovery: a key whose request is found is answered from it whatever the thread's session is now.
- The high review's (2026-12-04): a stale add or create of a thread whose newest row ended under a replacement
  session, and a stale retire of another machine's live row, are refused in the line's words before anything of
  the row is said; a retire whose seat went A to B before the verb's locks and back to A after them, and a thread
  its human opened that went on before the verb's look, are refused structured (SessionMoved), never in the verb's
  words; a bound request from outside, on a machine whose endpoint does not serve channels, stays pending with no
  statement written after a refill. Its re-review's: a create cut before its registration, its first member then
  purged from a terminal, replayed, registers nothing.
- Set 3 (#763), against a real copy of sminos 1.84.0, before set 2: the door's bound request left `pending`, the
  seat refilled, the older copy's pass places nothing and leaves it `pending`; this version's pass then refuses it
  `bound`. A terminal's unbound request is carried by the older copy as before, for the refilled seat's new session;
  a bound request of set 2's form, for contrast, the older copy places too. A door's `add` and a terminal's later
  `remove` for the same thread and session: the older copy carries the remove past the add it skips, and this
  version then refuses the add `superseded`, so the thread stays out, as the two were asked.

Hermetic: channel_act_rig.Door.
Run: python3 -B sminos/tests/test_channel_act_bound.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import fcntl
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

from channel_act_rig import DESK, Door, channels, door, doors, same_but_words, sminos, threads  # noqa: E402
import sminos_audience as audience  # noqa: E402
import test_threads as T  # noqa: E402


class Bound(Door):
    def refilled(self):
        """A seat whose stopped session was replaced by a new one (a refill): (thread, old session, new session)."""
        tid, old = self.stopped_seat()
        new, _, out = T.Sessions.refill(self, tid, alias="w")
        sminos.forget_caches()
        self.assertEqual(threads.get(tid)["current"], new, out)
        return tid, old, new

    def lines(self, tid, session):
        """One line of each bound act for the thread, `session` its bound."""
        return (("add", self.add(tid, session=session)), ("remove", self.add(tid, "remove", session=session)),
                ("create", self.create("launch", tid, session=session)))

    def stale(self, act, tid, old, new, then=door.NOTHING):
        """The refusal of a line bound to `old`, the thread now in `new`: the line's ids alone."""
        words = door.NOT_CURRENT % (tid[:8], old[:8], act, then)
        seat = sminos.reload_seat(tid)
        self.assertNotIn(new[:8], words)
        self.assertNotIn("%s/%s" % (seat["group"], seat["alias"]), words)
        return words

    def written(self):
        return {p: b for p, b in self.disk().items() if not p.endswith("ledger.json")}

    def channel_requests(self, cid=DESK):
        sminos.forget_caches()
        return [e for e in sminos.log_read(sminos.known_project(cid)) if e["kind"] == "channel-request"]

    def test_the_threads_current_session_applies_a_refilled_seats_new_one(self):
        tid, _, new = self.refilled()
        for act, line in self.lines(tid, new):
            with self.subTest(act):
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), (err, v))
        [launch] = self.named("launch")
        self.assertEqual(self.held(tid), [launch.id], "added, removed, and the new channel's first member")

    def test_a_seat_refilled_before_the_line_is_refused_and_the_key_answers_the_same_again(self):
        tid, old, new = self.refilled()
        self.assertEqual(self.act(self.add(tid, session=new))[1][0]["verdict"], "applied")   # for the remove
        held = self.held(tid)
        for act, line in self.lines(tid, old):
            with self.subTest(act):
                before = self.written()
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertEqual(v["words"], self.stale(act, tid, old, new))
                self.assertEqual(self.written(), before, "nothing written")
                self.assertEqual(self.ledger()["keys"][line["key"]]["verdict"], v, "kept")
                code, again, _ = self.act(line)
                self.assertEqual((code, again), (0, [v]), "the same key, the same refusal")
                self.assertEqual(self.written(), before)
        self.assertEqual(len(self.channel_requests()), 1, "the add's request alone")
        self.assertEqual(self.named("launch"), [])
        self.assertEqual(self.held(tid), held)

    def test_a_line_with_no_session_is_the_calls_refusal_kept_nowhere(self):
        tid, sid, _ = self.placed_thread()
        for act, line in self.lines(tid, sid):
            with self.subTest(act):
                del line["session"]
                before = self.disk()
                code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (2, []), err)
                self.assertIn("has a session", err)
                self.assertEqual(self.disk(), before, "nothing applied, no key kept")

    def test_a_thread_of_another_machine_is_held_to_the_session_its_row_names(self):
        far_t, far_s, _ = self.far("faraway", chans=())
        other = str(uuidlib.uuid4())
        before = self.written()
        code, [v], err = self.act(self.add(far_t, session=other))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(v["words"], door.NOT_CURRENT % (far_t[:8], other[:8], "add", door.NOTHING))
        self.assertEqual(self.written(), before)
        code, [v], err = self.act(self.add(far_t, session=far_s))
        self.assertEqual((code, v["verdict"]), (0, "pending"), err)

    def test_a_retire_refused_under_the_verbs_locks_for_a_session_that_moved_says_the_lines_words(self):
        tid, sid = self.stopped_seat()
        line = self.retire(tid, sid)
        real, got = sminos.retire_keyed, []

        def refilled_first(*a, **k):   # after the door's checks, before the verb's locks
            got.append(T.Sessions.refill(self, tid, alias="w")[0])
            return real(*a, **k)
        with mock.patch.object(sminos, "retire_keyed", refilled_first):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(v["words"], self.stale("retire", tid, sid, got[0]))
        self.assertFalse(threads.record_ended(threads.get(tid)))

    # ------------------------------------------------------------ the late check

    def test_a_refill_just_before_the_requests_append_is_refused_there(self):
        for op in ("add", "remove"):
            with self.subTest(op):
                tid, sid = self.stopped_seat("w-" + op)
                if op == "remove":
                    self.assertEqual(self.act(self.add(tid))[1][0]["verdict"], "applied")
                held, line = self.held(tid), self.add(tid, op, session=sid)
                count, real, got = len(self.channel_requests()), sminos.keep_stream, []

                def refill_first(project, *a, **k):   # after the door's early check, before the append's
                    if project.id == DESK and not got:
                        got.append(T.Sessions.refill(self, tid, alias="w-" + op)[0])
                    return real(project, *a, **k)
                with mock.patch.object(sminos, "keep_stream", refill_first):
                    code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertEqual(v["words"], self.stale(op, tid, sid, got[0]))
                self.assertEqual(len(self.channel_requests()), count, "nothing appended")
                self.assertEqual(self.held(tid), held)
                code, again, _ = self.act(line)
                self.assertEqual((code, again), (0, [v]))

    def test_a_refill_after_a_creates_registration_leaves_its_channel_with_no_member(self):
        tid, sid = self.stopped_seat()
        line = self.create("launch", tid, session=sid)
        real, got = sminos.register_if_absent, []

        def registered_then_refilled(project, *a, **k):
            out = real(project, *a, **k)
            if sminos.is_channel_id(project.id) and not got:
                got.append(T.Sessions.refill(self, tid, alias="w")[0])
            return out
        with mock.patch.object(sminos, "register_if_absent", registered_then_refilled):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(v["words"], self.stale("create", tid, sid, got[0], "nothing was recorded for it: launch "
                                                                          "stays registered with no member"))
        [launch] = self.named("launch")
        self.assertEqual(self.channel_requests(launch.id), [], "no first member's request")
        code, again, _ = self.act(line)
        self.assertEqual((code, again), (0, [v]))

    def test_a_refill_between_a_creates_plan_and_its_apply_registers_nothing(self):
        tid, sid = self.stopped_seat()
        line = self.create("launch", tid, session=sid)
        real, got = doors.Door.begin, []

        def begun_then_refilled(self_, *a, **k):
            real(self_, *a, **k)
            got.append(T.Sessions.refill(self, tid, alias="w")[0])
        with mock.patch.object(doors.Door, "begin", begun_then_refilled):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(v["words"], self.stale("create", tid, sid, got[0]))
        self.assertIn("intent", self.ledger()["keys"][line["key"]], "refused at the apply")
        self.assertEqual(self.named("launch"), [], "nothing registered")

    def test_the_request_is_appended_under_both_thread_stores_locks_and_carried_after_them(self):
        def busy(path):
            with open(path, "a") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(f, fcntl.LOCK_UN)
                return False
        locks = (os.path.join(sminos.root(), ".metalock"), os.path.join(threads.store_dir(), ".lock"))
        real = sminos.log_append
        for act in ("add", "create"):
            with self.subTest(act):
                tid, sid, _ = self.placed_thread()
                seen = []

                def append(project, writer, kind, **fields):
                    if kind == "channel-request":
                        seen.append([busy(p) for p in locks])
                    return real(project, writer, kind, **fields)
                line = self.add(tid) if act == "add" else self.create("launch", tid)
                with mock.patch.object(sminos, "log_append", append):
                    code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), err)
                self.assertEqual(seen, [[True, True]], "the append made under both")
                self.assertEqual(self.held(tid), [v["channel"]], "carried once they were let go")

    # ------------------------------------------------------------ the deferred carry

    def deferred(self, line, cut):
        """The line through the door with its machine's carrying held back: its kept verdict, or with `cut` the
        verdict it had in hand when it died before keeping it."""
        with mock.patch.object(channels, "carry_due", return_value=[]):
            if cut:
                return self.cut(line)
            code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        return v

    def shown(self, cid, rid):
        code, out = self.cli("channel", "show", cid, "--json")
        self.assertEqual(code, 0, out)
        [r] = [x for x in json.loads(out)["requests"] if x["id"] == rid]
        return r["state"], r["reason"]

    def test_a_pending_request_carried_after_a_refill_places_nothing_and_settles_refused(self):
        for act in ("add", "create"):
            for cut in (False, True):
                with self.subTest(act=act, cut=cut):
                    tid, sid = self.stopped_seat("w-%s-%d" % (act, cut))
                    name = "launch-%d" % cut
                    line = self.add(tid, session=sid) if act == "add" else self.create(name, tid, session=sid)
                    first = self.deferred(line, cut)
                    self.assertEqual(first["verdict"], "pending")
                    cid, rid = first["channel"], first["request"]
                    [r] = self.requests(rid) if act == "add" else \
                        [e for e in channels.requests_of(sminos.known_project(cid))[1] if e["id"] == rid]
                    self.assertEqual((r.get("session"), r["bound"]), (None, sid),
                                     "written bound to the line's session, in set 3's form")
                    held = self.held(tid)
                    new, _, _ = T.Sessions.refill(self, tid, alias="w-%s-%d" % (act, cut))
                    self.assertEqual(self.carry(cid), {rid: channels.Outcome("refused", "bound")})
                    self.assertEqual(self.held(tid), held, "nothing placed")
                    self.assertEqual(self.shown(cid, rid), ("refused", "bound"))
                    self.assertEqual(self.carry(cid), {}, "settled: carried no more")
                    code, [v], err = self.act(line)
                    self.assertEqual(code, 0, err)
                    if cut:
                        self.assertEqual((v["verdict"], v["words"]), ("refused", "refused: " + channels.WORDS["bound"]))
                        self.assertNotIn(new[:8], v["words"])
                    else:
                        self.assertEqual(v, first, "a kept verdict never changes; the request's state is shown")

    def test_a_request_written_any_other_way_is_carried_for_the_threads_new_session_as_before(self):
        tid, sid = self.stopped_seat()
        free = self.request(DESK, "add", sid, tid)
        bound = self.request(DESK, "remove", sid, tid, bound=True)
        new, _, _ = T.Sessions.refill(self, tid, alias="w")
        got = self.carry(DESK)
        self.assertEqual(got, {free["id"]: channels.Outcome("applied"), bound["id"]: channels.Outcome("refused", "bound")})
        self.assertEqual(self.held(tid), [DESK], "the unbound add placed the thread, now in its new session")

    # ------------------------------------------------------------ the high review's

    def ended_under_a_replacement(self):
        """Another machine's thread whose session `old` ended, then its replacement `new` (alias `replacement`):
        no live row, its newest ended row the replacement's. (thread, old, new)."""
        tid, old, new = str(uuidlib.uuid4()), str(uuidlib.uuid4()), str(uuidlib.uuid4())
        for sid, alias in ((old, "faraway"), (new, "replacement")):
            w = "beta/%s" % sid
            sminos.log_append(self.app, w, "joined", session=sid, alias=alias, name_source="user", machine="beta",
                              cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive", thread=tid)
            time.sleep(0.005)
            sminos.log_append(self.app, w, "retired", session=sid, reason="retire", by="", thread=tid)
            time.sleep(0.005)
        sminos.forget_caches()
        self.assertEqual(channels._ended_row(tid, "")[1].session, new)
        return tid, old, new

    def assert_line_words(self, v, act, tid, sid, *hidden):
        self.assertEqual(v["verdict"], "refused", v)
        self.assertEqual(v["words"], door.NOT_CURRENT % (tid[:8], sid[:8], act, door.NOTHING))
        for x in hidden:
            self.assertNotIn(x, v["words"])

    def test_a_stale_line_for_a_thread_whose_newest_row_ended_under_a_replacement_says_nothing_of_it(self):
        tid, old, new = self.ended_under_a_replacement()
        for act, line in (("add", self.add(tid, session=old)), ("create", self.create("launch", tid, session=old))):
            with self.subTest(act):
                code, [v], err = self.act(line)
                self.assertEqual(code, 0, err)
                self.assert_line_words(v, act, tid, old, "replacement", new[:8])
        code, [v], err = self.act(self.add(tid, session=new))
        self.assertEqual((v["verdict"], v["words"]), ("refused", "refused: it has ended: nothing was written"), err)

    def test_a_stale_retire_of_another_machines_live_row_says_nothing_of_it(self):
        far_t, far_s, _ = self.far("faraway", chans=())
        other = str(uuidlib.uuid4())
        code, [v], err = self.act(self.retire(far_t, other))
        self.assertEqual(code, 0, err)
        self.assert_line_words(v, "retire", far_t, other, "faraway", "beta", far_s[:8])
        code, [v], err = self.act(self.retire(far_t, far_s))
        self.assertEqual((v["verdict"], v["words"]), ("refused", "faraway is on beta"), err)

    def test_a_seat_moved_before_the_verbs_locks_and_back_after_them_is_refused_in_the_lines_words(self):
        tid, a = self.stopped_seat()
        line = self.retire(tid, a)
        guard, unlock, moved = sminos.seat_owner_guard, sminos.unlock, []

        def refilled_after_the_guard(*x, **k):   # A to B before locked_fresh's check under the seat's locks
            got = guard(*x, **k)
            moved.append(T.Sessions.refill(self, tid, alias="w")[0])
            return got

        def back_after(locks):   # B to A once the verb lets its locks go, before anything after it reads
            unlock(locks)
            if len(moved) == 1:
                moved.append(sminos.meta_set(tid, {"current": a}))
        with mock.patch.object(sminos, "seat_owner_guard", refilled_after_the_guard), \
                mock.patch.object(sminos, "unlock", back_after):
            code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(moved), 2, "both moves staged")
        self.assert_line_words(v, "retire", tid, a, moved[0][:8], "now holds", "g/w")
        self.assertFalse(threads.record_ended(threads.get(tid)))

    def test_a_thread_its_human_opened_that_went_on_before_the_verbs_look_is_refused_in_the_lines_words(self):
        tid, a = self.stopped()
        new, real = str(uuidlib.uuid4()), sminos.held_settled

        def advanced_first(thread_id, project, *x, **k):
            if threads.get(tid)["current"] == a:
                self.assertIsNotNone(threads.begin(tid, "advance", self.p, [], fields={"current": new}))
            return real(thread_id, project, *x, **k)
        with mock.patch.object(sminos, "held_settled", advanced_first):
            code, [v], err = self.act(self.retire(tid, a))
        self.assertEqual(code, 0, err)
        self.assertEqual(threads.get(tid)["current"], new)
        self.assert_line_words(v, "retire", tid, a, new[:8])
        self.assertFalse(threads.record_ended(threads.get(tid)))

    def test_a_bound_request_from_outside_stays_pending_where_the_endpoint_serves_no_channels(self):
        tid, sid = self.stopped_seat()
        e = self.remote(DESK, "add", sid, tid, bound=True)
        audience.keep_capabilities([])
        new, _, _ = T.Sessions.refill(self, tid, alias="w")
        self.assertEqual(self.carry(DESK), {e["id"]: channels.Outcome("pending", "no-channels")})
        self.assertEqual(self.statements(new, e["id"]), [], "no statement under the new session")
        self.assertEqual(self.shown(DESK, e["id"]), ("pending", None))

    def test_a_create_cut_before_its_registration_whose_member_was_then_purged_registers_nothing(self):
        tid, sid = self.stopped()
        line = self.create("launch", tid, session=sid)
        with mock.patch.object(sminos, "register_if_absent", side_effect=T.Killed), self.assertRaises(T.Killed):
            self.act(line)
        self.assertIn("intent", self.ledger()["keys"][line["key"]])
        code, out = self.cli("retire", self.member(sid).alias, "--purge")
        self.assertEqual(code, 0, out)
        self.assertIsNone(threads.get(tid), "purged: only its ended row is left")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertTrue(v["words"].endswith("refused: it has ended: nothing was written"), v)
        self.assertEqual(self.named("launch"), [], "nothing registered")

    # ------------------------------------------------------------ recovery

    def test_a_key_whose_request_is_found_answers_from_it_after_the_seat_is_refilled(self):
        tid, sid = self.stopped_seat()
        line = self.add(tid, session=sid)
        held = self.cut(line)
        new, _, _ = T.Sessions.refill(self, tid, alias="w")
        sminos.forget_caches()
        self.assertEqual(threads.get(tid)["current"], new)
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertTrue(same_but_words(v, held), (v, held))
        self.assertEqual(len(self.requests(held["request"])), 1, "one request")


# ------------------------------------------------------------ set 3: a carrier before set 3 (#763)

# Whole: a fetch by a short name fails on a shallow CI clone. sminos 1.84.0, main before set 2.
BEFORE_SET_2 = "7f65ec72ecebb8ea66c92df3c7558a798b728630"


def extracted(rev, dest):
    """The launcher of revision `rev`'s sminos, extracted under `dest` (test_words_asks.extracted's way)."""
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", rev + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", rev], check=True)
    archive = subprocess.run(["git", "-C", top, "archive", rev, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    return os.path.join(dest, "sminos", "skills", "sminos", "scripts", "sminos")


class OlderCarrier(Door):
    deferred, shown = Bound.deferred, Bound.shown

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="smo.", dir="/tmp")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.before = extracted(BEFORE_SET_2, cls.tmp)

    def older_pass(self):
        """The 1.84.0 copy's `daemon tick` on this machine's state: its channel pass carries every request it reads
        as one (sminos_daemon's channel pass, carry_due)."""
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        got = subprocess.run([self.before, "daemon", "tick"], env=env, cwd=self.root, capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        sminos.forget_caches()

    def test_a_carrier_before_set_3_places_no_bound_request_and_this_version_refuses_it(self):
        tid, sid = self.stopped_seat("w")
        free_t, free_s = self.stopped_seat("v")
        old_t, old_s = self.stopped_seat("u")
        v = self.deferred(self.add(tid, session=sid), cut=False)
        self.assertEqual(v["verdict"], "pending")
        rid = v["request"]
        free = self.request(DESK, "add", free_s, free_t)                 # a terminal's: unbound
        set2 = self.request(DESK, "add", old_s, old_t, bound=True)        # what the door wrote at set 2
        held = self.held(tid)
        news = {t: T.Sessions.refill(self, t, alias=a)[0] for t, a in ((tid, "w"), (free_t, "v"), (old_t, "u"))}
        self.older_pass()
        self.assertEqual(self.held(tid), held, "the older copy placed nothing for the bound request")
        self.assertEqual(self.shown(DESK, rid), ("pending", None))
        self.assertEqual([s for s in self.own(news[tid]) if s["kind"] == "channels"
                          and (s.get("answers") or {}).get("id") == rid], [], "and stated nothing of it")
        self.assertEqual(self.held(free_t), [DESK], "an unbound request, carried by the older copy as before")
        self.assertEqual(self.held(old_t), [DESK], "set 2's form, which the older copy read as unbound")
        self.assertEqual((self.shown(DESK, free["id"]), self.shown(DESK, set2["id"])),
                         (("applied", None), ("applied", None)))
        code, out = self.cli("daemon", "tick")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.shown(DESK, rid), ("refused", "bound"), "this version's pass refuses it")
        self.assertEqual(self.held(tid), held, "nothing placed")

    def test_a_bound_request_an_older_carrier_passed_by_for_a_later_one_is_refused_superseded(self):
        tid, sid = self.stopped_seat("w")
        v = self.deferred(self.add(tid, session=sid), cut=False)   # the door's add, then a terminal's remove
        self.assertEqual(v["verdict"], "pending")
        later = self.request(DESK, "remove", sid, tid)
        self.older_pass()
        self.assertEqual(self.shown(DESK, later["id"]), ("applied", None), "the older copy carried the remove")
        self.assertEqual(self.shown(DESK, v["request"]), ("pending", None), "past the add it skips")
        code, out = self.cli("daemon", "tick")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.shown(DESK, v["request"]), ("refused", "superseded"))
        self.assertNotIn(DESK, self.held(tid) or [], "out, as the add and then the remove were asked")


if __name__ == "__main__":
    unittest.main()
