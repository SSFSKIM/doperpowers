#!/usr/bin/env python3
"""What became of a message (sminos_fate; X11): two machines as two homes that share a log as the hub shares it
(home_rig.Two), a session at each with an inbox and a transcript, and the uplink's own part (Book, HubLog.show_notices)
run a turn at a time. What a sender is told at once, what it reads when it asks and as it moves, what it is told
unasked, and what it is never told."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import io
import json
import os
import sys
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import home_rig  # noqa: E402
import sheet_schema  # noqa: E402
from test_threads import sminos as S, threads  # noqa: E402
import sminos_arrival as A  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_fate as F  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_policy as policy  # noqa: E402

CAPS = ["access", "reach"]


class Pair(home_rig.Two):
    """`ma` has the sender, `mb` the recipient; `turn` is one machine's daemon and uplink at once."""

    def setUp(self):
        super().setUp()
        for name, value in (("SOON", 0.0), ("LATER", 0.0)):
            self.patch(F, name, value)
        self.patch(A, "daemon_runs", lambda: True)
        self.patch(A, "GRACE", 0.0)
        self.taken, self.books, self.hls = {}, {}, {}
        self.me, self.mine = self.opened(name="writer", inbox=True)
        self.at("mb")
        self.sid, self.proc = self.opened(name="planner", inbox=True)
        self.at("ma")
        self.sync()

    def patch(self, *a):
        p = mock.patch.object(*a)
        p.start()
        self.addCleanup(p.stop)

    def down(self, name, most=None):
        """As the uplink hands on what it stored: to the Book."""
        was = {m: self.count(m) for m in [name]}
        super().down(name, most)
        with self.on(name):
            for path in S._store_paths(self.p, "log"):
                got = S._log_file_events(path)[was[name].get(path, 0):]
                self.book(name).heard(self.p, [e for e in got if "verified" in e])

    def count(self, name):
        with self.on(name):
            return {path: len(S._log_file_events(path)) for path in S._store_paths(self.p, "log")}

    def book(self, name):
        return self.books.setdefault(name, F.Book(lambda line: self.fail(line)))

    def hl(self, name):
        if name not in self.hls:
            self.hls[name] = hublog.HubLog(self.p, {"machine": name, "org": "org-1", "url": "http://127.0.0.1:9"})
        return self.hls[name]

    def turn(self, name):
        """What the uplink does about fates between two frames."""
        with self.on(name):
            S.forget_caches()
            book, hl = self.book(name), self.hl(name)
            for k in book.due:
                book.due[k] = 0.0
            book.answered(self.p.id)
            for k in book.due:
                book.due[k] = 0.0
            book.turn(hl)
            hl.show_notices()

    def passes(self, name):
        """A pass of the machine's daemon over what is owed to the session it has, and a look at its arrivals."""
        with self.on(name):
            S.forget_caches()
            A.visit_all()
            sid = self.sid if name == "mb" else self.me
            m = self.member(sid)
            if m is not None:
                S.deliver_next(self.p, m)
            A.visit_all()

    def round(self):
        """Everything once: up, down, delivered at the recipient's, told, up, down, read at the sender's."""
        self.sync()
        self.passes("mb")
        self.turn("mb")
        self.sync()
        self.turn("ma")

    def say(self, text="m-1", to=None, writer=None, **fields):
        w = writer or S.writer_id(self.me)
        return S.log_append(self.p, w, "say", **{"from": "writer", "text": text, "to": to or [
            {"session": self.sid, "alias": "planner"}], **fields})

    def steps(self, session=None):
        with self.on("ma"):
            S.forget_caches()
            return [[(r["step"], r.get("why")) for r in m["to"]] for m in F.fates(session or self.me)]

    def one(self):
        [[got]] = self.steps()
        return got[0] if got[1] is None else got

    def listed(self):
        with self.on("ma"):
            S.forget_caches()
            return [[(r["step"], r.get("why")) for r in m["to"]] for m in F.listing(self.me)]

    def told(self):
        """The unasked lines the sender's session was given."""
        with self.on("ma"):
            return [line for t in self.inbox(self.me) for line in t.splitlines() if "[sminos:" in line or "held;" in line
                    or "was not delivered" in line]

    def asked(self, *argv, session=None, code=None):
        """`sminos fate`'s words."""
        out, err = io.StringIO(), io.StringIO()
        with self.on("ma"), mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=session or self.me), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            S.forget_caches()
            try:
                S.main(["fate", *argv])
                got = None
            except SystemExit as e:
                got = e.code
        self.assertEqual(got, code, err.getvalue())
        return out.getvalue() or err.getvalue()


class Moves(Pair):
    def test_it_moves_with_the_evidence(self):
        self.say()
        self.assertEqual(self.one(), "kept")
        self.up("ma")
        self.assertEqual(self.one(), "left")
        self.round()
        self.assertEqual(self.one(), "handed")
        with self.on("mb"):
            self.read(self.sid)
        self.round()
        self.assertEqual(self.one(), "entered")
        self.assertEqual(self.listed(), [[("entered", None)]])
        with self.on("mb"):
            S.log_append(self.p, S.writer_id(self.sid), "say", **{"from": "planner", "text": "f-1", "to": [
                {"session": self.me, "alias": "writer"}]})
        self.round()
        self.assertEqual(self.one(), "answered")
        self.assertEqual(self.listed(), [[("answered", None)]])
        self.assertEqual(self.told(), [], "an arrival is told in no notice")

    def test_one_message_to_four_recipients_in_four_states_gives_four_answers(self):
        with self.on("mb"):
            stopped, proc = self.opened(name="resting", inbox=True)
            self.end(proc)
            done, proc = self.opened(name="done", inbox=True)
            self.end(proc)
            self.tick()
        self.sync()
        ghost = str(uuid.uuid4())
        self.say(to=[{"session": x, "alias": a} for x, a in (
            (self.sid, "planner"), (stopped, "resting"), (done, "done"), (ghost, "ghost"))])
        self.sync()
        with self.on("mb"):
            S.lifecycle(self.p, done, "retired", reason="retire")
            S.sibling_module("sminos_outcomes").settle_ended(self.p, done)
            m = self.member(stopped)
            S.deliver_next(self.p, m)
        self.passes("mb")
        self.turn("mb")
        self.sync()
        self.assertEqual(self.steps(), [[("handed", None), ("held", "mode"), ("undelivered", "ended"), ("left", None)]])
        self.turn("ma")
        said = self.told()
        self.assertEqual(len(said), 2, said)
        self.assertIn("to resting on mb is held: a wake would run it in a mode that asks for approval; it is handed "
                      "over once the session runs again", said[0])
        self.assertIn("to done on mb was not delivered: its session ended first. If the session runs again, send it "
                      "again: nothing else will", said[1])

    def test_a_sender_that_was_off_learns_it_on_its_return(self):
        self.say()
        self.round()
        with self.on("mb"):
            self.read(self.sid)
        self.up("ma")
        self.down("mb")
        self.passes("mb")
        self.turn("mb")
        self.books.pop("ma"), self.hls.pop("ma")   # another process, nothing of the last one's in it
        self.up("mb")
        self.turn("ma")
        self.assertEqual(self.one(), "handed")
        self.down("ma")
        self.assertEqual(self.one(), "entered")
        self.turn("ma")
        self.assertEqual(self.listed(), [[("entered", None)]])

    def test_a_lost_one_goes_back_and_given_up_on_is_told_once(self):
        self.say()
        self.round()
        self.patch(A, "RESENDS", 0)
        with self.on("mb"):
            self.end(self.proc)
            os.unlink(self.inboxes.pop(self.sid))
            self.restarted()
            self.peer_set(self.proc, procStart="later", startedAt=int(time.time() * 1000) + 5000,
                          sessionSince=int(time.time() * 1000) + 5000)
        for _ in range(3):
            self.round()
        self.assertEqual(self.steps(), [[("undelivered", "lost")]])
        self.assertEqual(len(self.told()), 1, self.told())
        self.assertIn("to planner on mb was not delivered: it was given to the session several times", self.told()[0])

    def test_what_an_ended_session_had_not_read_did_not_arrive(self):
        self.say()
        self.round()
        with self.on("mb"):
            self.end(self.proc)
            self.passes("mb")
        self.turn("mb"), self.sync()
        self.assertEqual(self.one(), "handed", "stopped, it may have it yet")
        with self.on("mb"):
            S.lifecycle(self.p, self.sid, "retired", reason="retire")
            S.forget_caches()
            A.visit_all()
        self.turn("mb"), self.sync()
        self.assertEqual(self.steps(), [[("undelivered", "ended")]])

    def test_given_up_on_it_is_not_owed_again_where_the_session_moves(self):
        e = self.say()
        self.round()
        with self.on("mb"):
            F.note(self.p, self.sid, e, "undelivered", "lost")   # what the look says of its last copy
            self.assertEqual(F.given_up(self.p, self.sid), {(e["writer"], e["seq"])})
        self.move(src="mb", dst="ma")
        with self.on("ma"):
            S.forget_caches()
            m = self.member(self.sid)
            self.assertEqual([x["text"] for x in S.owed(self.p, m)], [])
            self.assertEqual(self.got(), [])
        self.assertEqual(self.steps(), [[("undelivered", "lost")]], "its evidence came with it")

    def test_given_up_on_outlives_everything_that_came_after_it(self):
        e = self.say()
        self.sync()
        self.patch(F, "MOST", 2)
        with self.on("mb"):
            F.note(self.p, self.sid, e, "undelivered", "failed")
            for n in range(5):
                F.note(self.p, self.sid, dict(e, seq=100 + n), "handed")
            self.assertEqual(F.given_up(self.p, self.sid), {(e["writer"], e["seq"])})
            self.assertEqual(len(F._load(F._rel(self.p, self.sid))), 3)

    def test_an_uncertain_hand_over_is_not_known(self):
        e = self.say()
        self.round()
        with self.on("mb"):
            F.note_outcome(self.p, self.sid, e, "sent?")
        self.turn("mb"), self.sync()
        self.assertEqual(self.one(), "unknown")
        self.assertIn("not known. Sent again it may arrive twice", self.asked())

    def test_a_position_the_hub_holds_a_void_at_did_not_arrive(self):
        e = self.say()
        self.up("ma")
        self.assertEqual(self.one(), "left")
        with self.on("ma"):
            path = os.path.join(self.p.home, S.UPLINK_STATE)
            d = S.json_at(path)
            for more in ({"dead": {e["writer"]: {"at": [e["seq"]], "last": e["seq"]}}}, {"voided": {e["writer"]: [e["seq"]]}}):
                S.write_json(path, dict(d, **more))
                self.assertEqual(self.steps(), [[("undelivered", "not-reachable")]])
            S.write_json(path, d)
            S.write_json(os.path.join(self.p.home, "uplink-taken.json"), {"taken": {}, "conflicts": {e["writer"]: e["seq"]}})
        self.assertEqual(self.one(), "kept", "the hub holds another event there")

    def test_a_reply_that_went_to_the_senders_own_project_answers(self):
        self.say()
        self.round()
        with self.on("mb"):
            self.read(self.sid)
        self.round()
        other = "7a000001-0000-4000-8000-00000000000b"
        with self.on("mb"):
            S.log_append(self.p, S.writer_id(self.sid), "say", **{"from": "planner", "text": "f-1", "to": [
                {"session": self.me, "alias": "writer", "project": other}], "copy": "%s:mb/%s:7" % (other, self.sid)})
        self.round()
        with self.on("ma"):
            [m] = F.fates(self.me)
        self.assertEqual((m["to"][0]["step"], m["to"][0]["ref"]), ("answered", self.sid[:8] + ":7"))

    def test_the_hub_is_asked_what_it_holds_while_nothing_else_says_that_it_left(self):
        asked = []
        self.patch(F, "ASK", 0.0)
        self.books["ma"] = F.Book(lambda line: self.fail(line), asked.append)
        self.say()
        self.turn("ma")
        self.turn("ma")
        self.turn("ma")
        self.assertEqual(asked[:1], [self.p.id])
        self.up("ma")
        self.turn("ma")
        n = len(asked)
        self.turn("ma")
        self.assertEqual((len(asked), self.one()), (n, "left"))

    def test_for_a_session_maws_runs_the_receipts_admission_is_the_arrival(self):
        self.say()
        self.sync()
        hd = S.holder_module()
        self.patch(hd, "admitted", lambda *_: True)
        self.patch(hd, "admitted_at", lambda *_: "2026-12-30T01:02:03.000Z")
        self.passes("mb")
        self.turn("mb"), self.sync()
        with self.on("ma"):
            [m] = F.fates(self.me)
        self.assertEqual((m["to"][0]["step"], m["to"][0]["at"]), ("entered", "2026-12-30T01:02:03.000Z"))

    def test_a_receipt_nothing_was_written_for_is_no_hand_over(self):
        self.assertEqual(F.of_outcome(S.HOLDER_AWAITING), ("there", ""))
        self.assertEqual(F.of_outcome(S.HOLDER_AWAITING, written=True), ("handed", ""))

    def test_an_attempt_cut_off_or_that_failed_past_its_start_is_not_known(self):
        e = self.say()
        self.sync()
        with self.on("mb"):
            hd = S.holder_module()
            path = hd._receipt_path(hd.key_hash(self.p.id, self.sid, e["writer"], e["seq"]))
            for attempt, step in (({"state": "prepared"}, "there"), ({"state": "pushed", "open": [0, None, False]}, "unknown"),
                                  ({"state": "pushed", "unsure": True}, "unknown"), ({"state": "pushed"}, "handed")):
                S.write_json(path, {"v": 1, "hash": S.event_hash(e), "attempt": attempt})
                F.note_outcome(self.p, self.sid, e, S.HOLDER_AWAITING)
                self.assertEqual(F.noted(self.p, self.sid, e["writer"], e["seq"])["step"], step, attempt)

    def near(self, name="near"):
        """Another session of the sender's machine."""
        with self.on("ma"):
            return self.opened(name=name, inbox=True)[0]

    def test_within_this_machine_what_will_be_tried_again_is_not_lost(self):
        sid = self.near()
        with self.on("ma"):
            e = self.say(to=[{"session": sid, "alias": "near"}])
            F.note(self.p, sid, e, "undelivered", "failed")
        self.assertEqual(self.one(), "there")
        with self.on("ma"):
            S.delivered_settle(self.p, sid, e["writer"], e["seq"])
        self.assertEqual(self.one(), ("undelivered", "failed"))

    def test_within_this_machine_the_last_word_is_of_whichever_session_has_it_now(self):
        sid, job = self.near(), self.near("job")
        with self.on("ma"):
            e = self.say(to=[{"session": sid, "alias": "near"}])
            F.note(self.p, sid, e, "handed")
            S.log_append(self.p, S.writer_id(sid), "retired", session=sid, reason="continued", to=job)
            on = dict(e, to=[{"session": job}])
            F.note(self.p, job, on, "held")
        self.assertEqual(self.one(), "held")
        with self.on("ma"):
            F.note(self.p, sid, e, "entered")
            F.note(self.p, job, on, "there")
        self.assertEqual(self.one(), "entered")

    def test_what_arrived_is_never_unsaid(self):
        e = self.say()
        self.round()
        with self.on("mb"):
            self.read(self.sid)
        self.round()
        with self.on("mb"):
            F.note(self.p, self.sid, e, "undelivered", "failed")
            F.note(self.p, self.sid, e, "handed")
        self.round()
        self.assertEqual(self.one(), "entered")


class Told(Pair):
    def refuse(self):
        """`mb` takes nothing from elsewhere."""
        with self.on("mb"):
            path = policy.policy_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                json.dump({"read_only": True}, f)

    def test_one_notice_for_all_of_them_across_restarts(self):
        self.refuse()
        for n in range(3):
            self.say("m-%d" % n)
        for _ in range(3):
            self.round()
            self.books.clear(), self.hls.clear(), F._NEXT.clear()   # each machine's uplink another process
        self.assertEqual(self.steps(), [[("undelivered", "read-only")]] * 3)
        frames = [t for t in self.inbox(self.me) if "was not delivered" in t]
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].count("to planner on mb was not delivered: mb takes nothing from another machine"), 3)

    def test_to_a_sender_that_stopped_it_waits_for_its_start(self):
        self.refuse()
        self.say()
        proc, inbox = self.mine, self.inboxes[self.me]
        self.end(proc)
        self.round()
        self.assertEqual(self.steps(), [[("undelivered", "read-only")]])
        with self.on("ma"):
            text, names = F.start_lines(self.me)
            self.assertIn("was not delivered: mb takes nothing", text)
            self.assertEqual(F.start_lines(self.me)[0], text, "said again until it was kept that it was")
            F.tell(self.me, names)
            self.assertEqual(F.start_lines(self.me), ("", {}))
        self.assertEqual(os.path.getsize(inbox), 0)

    def test_a_start_says_three_and_where_the_rest_is(self):
        self.refuse()
        self.end(self.mine)
        for n in range(5):
            self.say("m-%d" % n)
        self.round()
        with self.on("ma"):
            text, names = F.start_lines(self.me)
        self.assertEqual((text.count("\n- "), len(names)), (4, 5), text)
        self.assertIn("2 more: `sminos fate` lists them", text)

    def test_a_hold_it_was_told_of_as_it_sent_is_not_told_again(self):
        with self.on("mb"):
            self.end(self.proc)
            self.tick()
        self.sync()
        with self.on("ma"), mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=self.me):
            out = self.cli("say", "--to", "@planner", "--", "m-1")
        self.assertIn("recorded and held on mb", str(out))
        self.round()
        self.assertEqual(self.steps(), [[("held", "mode")]])
        self.assertEqual(self.told(), [])

    def test_a_hold_within_this_machine_that_the_tool_said_is_not_told_again(self):
        with self.on("ma"):
            other, proc = self.opened(name="resting", inbox=True)
            self.end(proc)
            self.tick()
            with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=self.me):
                self.assertIn("held", str(self.cli("say", "--to", "@resting", "--", "m-1")))
        self.turn("ma"), self.turn("ma")
        self.assertEqual(self.told(), [])

    def test_a_first_attempt_that_failed_is_not_told_as_the_last(self):
        with self.on("ma"):
            other, _ = self.opened(name="near", inbox=True)
            told = mock.patch.object(F, "tell")
            with mock.patch.object(S.control_module(), "push_live", side_effect=S.SendFailed("before", "no inbox")), \
                    mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=self.me), told as tell:
                self.cli("say", "--to", "@near", "--", "m-1")
            self.assertEqual(tell.call_args_list, [])
        self.assertEqual(self.one(), "there")

    def test_a_notice_waits_for_its_session_as_long_as_what_it_says_is_kept(self):
        self.refuse()
        self.end(self.mine)
        self.say()
        self.round()
        with self.on("ma"):
            path = os.path.join(self.p.home, S.UPLINK_STATE)
            for days, left in ((3, 1), (15, 0)):
                d = S.json_at(path)
                d["fates"][0]["ts"] = F.iso(time.time() - days * 86400)
                S.write_json(path, d)
                self.hls.clear()
                self.hl("ma").show_notices()
                self.assertEqual(len(S.json_at(path)["fates"]), left)

    def test_an_old_one_no_notice_named_is_found_by_asking(self):
        self.refuse()
        self.say(ts=F.iso(time.time() - 3 * 86400))
        self.round()
        self.assertIn("mb takes nothing from another machine", self.asked())

    def test_what_a_sender_was_told_goes_with_it(self):
        self.refuse()
        self.say()
        self.round()
        self.assertEqual(len(self.told()), 1)
        with self.on("ma"):
            home = S.sibling_module("sminos_home")
            self.assertIn("fates/told/%s.json" % self.me, home._records(self.me, None))
            self.assertIn("fates/%s.json" % self.me, home._here_only(self.me, None))

    def test_a_hub_refusal_is_one_of_them_and_one_from_before_is_not_told_again(self):
        ghost = [{"session": str(uuid.uuid4()), "alias": "ghost"}]
        with mock.patch.object(home_rig.Two, "takes", lambda *_: False):
            old = self.say("m-0", to=ghost, ts="2026-12-01T00:00:00.000Z")
            e = self.say(to=ghost)
            self.up("ma")
        with self.on("ma"):
            d = S.json_at(os.path.join(self.p.home, S.UPLINK_STATE))
            self.assertEqual(sorted(d["withheld"][e["writer"]])[-2:], [old["seq"], e["seq"]])
        self.turn("ma")
        self.assertEqual(self.told(), [], "sent before this machine kept fates")
        time.sleep(0.002)   # a message's time is cut to the millisecond: one sent in the same one reads as from before
        with mock.patch.object(home_rig.Two, "takes", lambda *_: False):
            self.say("m-2", to=ghost)
            self.up("ma")
        self.hl("ma").refused_now.add(e["writer"])
        self.turn("ma")
        self.assertEqual(len(self.told()), 1, self.told())
        self.assertIn("to ghost was not delivered: no session you can reach there goes by that name", self.told()[0])


class Rights(Pair):
    """Whose word it is, and who may be told."""

    def setUp(self):
        super().setUp()
        for name in ("ma", "mb"):
            with self.on(name):
                audience.keep_capabilities(CAPS)
                for sid, owner in ((self.me, "ann"), (self.sid, "bob")):
                    audience.keep_audience({"session": sid, "owners": [owner], "members": None, "digest": None,
                                            "policyRev": 0})

    def close(self, sid=None, told=True):
        """The recipient's owner takes it back: the word at both machines, and the notice the hub serves the one it
        withdraws it from."""
        sid = sid or self.sid
        with self.on("mb"):
            path = S.records_module().record_path(sid)
            S.write_json(path, dict(S.json_at(path), access="private", policyRev=1))
        for name in ("ma", "mb") if told else ("mb",):
            with self.on(name):
                audience.keep_audience({"session": sid, "owners": ["bob"], "members": ["bob"], "digest": None,
                                        "policyRev": 1})
                if name == "ma":
                    w = "mb/" + sid
                    path = S.writer_path(self.p, w)
                    held = self.hub.setdefault((self.p.id, w), [])
                    self.assertEqual(len(held), len(S._log_file_events(path)))
                    with self.on("mb"):
                        e = S.log_append(self.p, w, "unlisted", session=sid)
                    self.up("mb")
                    self.down("ma")
                    with open(path) as f:
                        text = f.read().replace('"kind": "unlisted"', '"kind": "unlisted", "policyRev": 1')
                    with open(path, "w") as f:
                        f.write(text)
                    self.assertTrue(e)
            S.forget_caches()

    def surfaces(self):
        """Everything a sender can read of it, but for the name, the ref and the times."""
        words = self.asked("--json"), self.asked()
        with self.on("ma"):
            S.forget_caches()
            listed = F.listing(self.me)
        rows = [r for m in json.loads(words[0])["messages"] + listed for r in m["to"]]
        plain = [{k: v for k, v in r.items() if k not in ("session", "alias", "at")} for r in rows]
        return plain, [line.partition(": ")[2] for line in words[1].splitlines() if line.startswith("  ")], self.told()

    def test_closed_after_the_hub_took_it_reads_as_one_that_is_gone(self):
        self.say()
        self.round()
        self.assertEqual(self.one(), "handed")
        self.close()
        self.turn("ma")
        closed = self.surfaces()
        self.assertEqual(closed[0], [{"n": 0, "step": "left"}] * 2)
        self.end(self.mine)
        self.fresh()
        gone = str(uuid.uuid4())
        self.say(to=[{"session": gone, "alias": "gone"}])
        self.up("ma")
        self.turn("ma")
        self.assertEqual(self.surfaces(), closed)

    def test_a_start_says_nothing_of_one_that_was_closed_since_it_was_listed(self):
        self.say()
        self.sync()
        with self.on("mb"):
            F.note(self.p, self.sid, S.log_read(self.p)[-1], "undelivered", "read-only")
        self.end(self.mine)
        self.turn("mb"), self.sync(), self.turn("ma")
        with self.on("ma"):
            self.assertIn("takes nothing", F.start_lines(self.me)[0])
        self.close()
        with self.on("ma"):
            self.assertEqual(F.start_lines(self.me), ("", {}))
        self.books.pop("ma")   # its uplink begins again, the withdrawal in its log already
        self.turn("ma"), self.turn("ma")
        self.assertEqual(self.listed(), [[("left", None)]])

    def test_a_session_that_continues_it_speaks_by_its_own_reach(self):
        self.say()
        self.round()
        with self.on("mb"):
            job, _ = self.opened(name="planner-job", inbox=True)
            S.log_append(self.p, S.writer_id(self.sid), "retired", session=self.sid, reason="continued", to=job)
        for name in ("ma", "mb"):
            with self.on(name):
                audience.keep_audience({"session": job, "owners": ["bob"], "members": None, "digest": None, "policyRev": 0})
        e = next(e for e in S._own_events(self.p, self.me) if e["kind"] == "say")
        with self.on("mb"):
            F.note(self.p, job, dict(e, to=[{"session": job}]), "entered")
        self.turn("mb"), self.sync()
        self.assertEqual(self.one(), "entered")
        self.close(job)
        self.assertEqual(self.one(), "handed", "what the one it wrote to said stands")

    def test_a_notice_to_a_session_that_continues_the_sender_is_by_its_own_reach(self):
        self.patch(audience, "reach_capable", lambda: True)
        self.say()
        self.sync()
        with self.on("mb"):
            F.note(self.p, self.sid, S.log_read(self.p)[-1], "undelivered", "failed")
            S.delivered_settle(self.p, self.sid, S.writer_id(self.me).replace("mb/", "ma/"), 10 ** 6)
        with self.on("ma"):
            job, _ = self.opened(name="writer-job", inbox=True)
            audience.keep_audience({"session": job, "owners": ["cat"], "members": None, "digest": None, "policyRev": 0})
        self.turn("mb"), self.sync()
        with self.on("ma"):
            said = [r["step"] for m in F.fates(self.me, reader=job) for r in m["to"]]
            self.assertEqual(said, ["undelivered"])
            could = S.streams_for
            self.patch(S, "streams_for", lambda p, s, to: could(p, s, to) if s != job else self.unreachable())
            self.assertEqual([r["step"] for m in F.fates(self.me, reader=job) for r in m["to"]], ["left"])
            self.assertEqual([r["step"] for m in F.fates(self.me) for r in m["to"]], ["undelivered"])
            S.log_append(self.p, S.writer_id(self.me), "retired", session=self.me, reason="continued", to=job)
        self.turn("ma"), self.turn("ma")
        self.assertEqual(self.told(), [])
        self.assertEqual(self.inbox(job), [], "nor is the notice")

    def unreachable(self):
        raise audience.Unreachable("closed to it")

    def test_one_closed_while_no_uplink_ran_is_looked_at_as_it_begins(self):
        self.say()
        self.round()
        with self.on("mb"):
            self.read(self.sid)
        self.round()
        with self.on("mb"):
            S.log_append(self.p, S.writer_id(self.sid), "say", **{"from": "planner", "text": "f-1", "to": [
                {"session": self.me, "alias": "writer"}]})
        self.round()
        self.assertEqual(self.listed(), [[("answered", None)]])
        self.close()
        self.books.pop("ma")
        with self.on("ma"):
            seen = os.path.join(F.home(), ".seen")
            open(seen, "w").close()
            os.utime(seen, (time.time() + 3600,) * 2)
        self.turn("ma")
        self.assertEqual(self.listed(), [[("left", None)]])

    def test_why_one_of_this_machine_is_held_is_its_owners_to_read(self):
        self.patch(audience, "reach_capable", lambda: True)
        with self.on("ma"), mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=self.me):
            other, proc = self.opened(name="resting", inbox=True)
            self.end(proc)
            self.tick()
            for owner, seen in (("bob", False), ("ann", True)):
                audience.keep_audience({"session": other, "owners": [owner], "members": None, "digest": None, "policyRev": 0})
                self.assertEqual("asks for approval" in str(self.cli("say", "--to", "@resting", "--", "m-1")), seen, owner)

    def test_its_machine_reports_nothing_once_it_is_closed(self):
        self.say()
        self.sync()
        self.close(told=False)
        self.passes("mb")
        self.turn("mb")
        with self.on("mb"):
            self.assertEqual([e for e in S.log_read(self.p) if e["kind"] == "fate"], [])

    def test_a_report_under_its_name_by_another_machine_is_not_believed(self):
        e = self.say()
        self.up("ma")
        with self.on("ma"):
            for writer, signer in (("mc/" + self.sid, "ref-mc"), ("mb/" + self.sid, "ref-mc"),
                                   ("mb/" + str(uuid.uuid4()), "ref-mb")):
                path = S.writer_path(self.p, writer)
                n = len(S._log_file_events(path))
                with open(path, "a") as f:
                    f.write(json.dumps({"v": 1, "writer": writer, "seq": n + 1, "ts": S.now(ms=True), "kind": "fate",
                                        "session": self.me, "of": [{"writer": e["writer"], "seq": e["seq"], "n": 0,
                                                                    "step": "entered", "at": S.now(ms=True)}],
                                        "verified": {"signer": {"kind": "machine", "ref": signer}}}) + "\n")
        self.assertEqual(self.one(), "left")

    def test_why_it_is_held_is_its_owners_to_read(self):
        self.patch(audience, "reach_capable", lambda: True)
        self.say()
        self.sync()
        with self.on("mb"):
            self.end(self.proc)
            self.tick()
        self.round()
        self.round()
        self.assertEqual(self.steps(), [[("held", None)]])
        self.assertNotIn("mode", " ".join(self.told()))
        with self.on("ma"):
            audience.keep_audience({"session": self.sid, "owners": ["ann"], "members": None, "digest": None,
                                    "policyRev": 0})
        self.assertEqual(self.steps(), [[("held", "mode")]])


class Shape(Pair):
    TYPES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "types", "fates")

    def test_the_listing_and_the_example_are_of_the_published_shape(self):
        with open(os.path.join(self.TYPES, "schema", "fates.schema.json")) as f:
            schema = json.load(f)
        self.assertEqual(schema["properties"]["messages"]["items"]["properties"]["to"]["items"]["properties"]["step"][
            "enum"], list(F.STEPS))
        with open(os.path.join(self.TYPES, "examples", "fates.json")) as f:
            self.assertEqual(sheet_schema.errors(schema, json.load(f)), [])
        self.say()
        self.round()
        with self.on("ma"), open(F.listing_path(self.me)) as f:
            self.assertEqual(sheet_schema.errors(schema, json.load(f)), [])


class Costs(Pair):
    def test_a_burst_is_one_report_and_at_rest_nothing_is_written(self):
        for n in range(40):
            self.say("m-%d" % n)
        self.patch(A, "UNREAD_MAX", 100), self.patch(A, "PACE_MAX", 1000)
        self.sync()
        self.passes("mb")
        with self.on("mb"):
            self.read(self.sid)
        self.passes("mb")
        self.turn("mb")
        with self.on("mb"):
            fates = [e for e in S.log_read(self.p) if e["kind"] == "fate"]
        self.assertEqual([len(e["of"]) for e in fates], [40])
        self.sync()
        self.turn("ma")
        self.assertEqual(self.steps(), [[("entered", None)]] * 40)
        before = {n: self.files(n) for n in self.env}
        for name in self.env:
            self.turn(name)
        self.assertEqual({n: self.files(n) for n in self.env}, before)

    def test_a_run_of_arrivals_is_a_report_every_few_seconds(self):
        self.patch(F, "SOON", 5.0)
        e, t = self.say(), time.time()
        self.sync()
        for n in range(40):
            with self.on("mb"), mock.patch.object(time, "time", lambda n=n: t + n / 4):
                F.note(self.p, self.sid, dict(e, seq=e["seq"] + n), "entered")
                F.publish(self.p, t + n / 4)
        with self.on("mb"):
            fates = [e for e in S.log_read(self.p) if e["kind"] == "fate"]
        self.assertLessEqual(len(fates), 2)

    def files(self, name):
        root = self.env[name][1]
        return {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns for d, _, fs in os.walk(root) for f in fs
                if f != ".seen" and not f.endswith(".lock")}


if __name__ == "__main__":
    unittest.main(verbosity=2)
