#!/usr/bin/env python3
"""Every way to a session that moved, one by one (sminos_home; D6 to D8 of the session move, contracts X1 and X2):
channels, subagents, the hub's verdict on its move, the uplink, the check. The rig is home_rig.py's."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import datetime
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from home_rig import DESK, OP, S, Two  # noqa: E402
from test_threads import threads, records  # noqa: E402
from test_snapshots import Lane  # noqa: E402
import fed_link  # noqa: E402
import test_task_delivery as task_delivery  # noqa: E402
import test_tasks_telling as telling  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_channels as channels  # noqa: E402
import sminos_control as control  # noqa: E402
import sminos_doors as doors  # noqa: E402
import sminos_handoff as handoff  # noqa: E402
import sminos_home as H  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_landing as landing  # noqa: E402
import sminos_marker as marker  # noqa: E402
import sminos_members as members  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_sheet as sheet  # noqa: E402
import sminos_tasks as tasks  # noqa: E402
import sminos_uplink as uplink  # noqa: E402
import sminos_words as words  # noqa: E402
import sminos_words_act as words_act  # noqa: E402

AGENT = "a0123456789abcdef"
FAR = "mc/%s" % uuid.uuid4()


def frame(p, e):
    return "[sminos chat %s %s from x → @you]\n%s" % (p.name, S.event_ref(e), e["text"])


class Records(Two):
    def test_while_gated_a_process_of_it_makes_nothing_of_it_at_the_destination(self):
        self.begin()
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, OP)
        self.carry()
        self.at("mb")
        H.install(self.sid, OP)
        self.restarted()
        before = json.dumps(records.read(self.sid)), json.dumps(threads.get(self.tid))
        self.reconcile()
        self.tick()
        self.assertEqual(self.own(self.sid), [e for e in self.own(self.sid) if e["writer"].startswith("ma/")])
        self.assertEqual((json.dumps(records.read(self.sid)), json.dumps(threads.get(self.tid))), before)
        row = self.member(self.sid)
        self.assertEqual((row.machine, row.local), ("ma", False), "a member of the machine it left still")
        self.assertIn("may not act yet", marker.silent(self.sid))

    def test_taken_off_again_the_destination_has_what_an_earlier_stay_left(self):
        self.begin()
        self.move()                       # to mb, and back: mb keeps what it had put aside of no use
        self.sync()
        self.move("op-2", "mb", "ma")
        self.sync()
        with self.on("mb"):
            path = S.project_path(self.p, "delivered", self.sid + ".json")
            S.write_json(path, {"ma/x": {"settled": 9}})
            before = marker.read(self.sid)
        H.hold(self.sid, "op-3", {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, "op-3")
        self.carry("op-3")
        with self.on("mb"):
            H.install(self.sid, "op-3")
            self.assertEqual(marker.read(self.sid)["state"], "gated")
            with open(path) as f:
                self.assertNotIn("ma/x", json.load(f), "an earlier stay's records are replaced, not merged")
            H.uninstall(self.sid, "op-3")
            with open(path) as f:
                self.assertEqual(json.load(f), {"ma/x": {"settled": 9}})
            self.assertEqual({k: v for k, v in marker.read(self.sid).items() if k != "at"},
                             {k: v for k, v in before.items() if k != "at"})
            self.assertIsNone(records.read(self.sid))

    def test_its_thread_is_found_as_soon_as_it_lives_here_though_its_files_stand_still(self):
        self.begin()
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, OP)
        self.carry()
        self.at("mb")
        H.install(self.sid, OP)
        self.restarted("bg")
        old = time.time() - 60
        for r, dirs, files in os.walk(S.root()):
            for n in (*files, ""):
                os.utime(os.path.join(r, n), (old, old))
        S.forget_caches()
        self.assertEqual((threads._live_index().get(self.sid), threads._live_threads(), threads._aside_index()),
                         (None, [], {}))
        H.arrived(self.sid, OP)
        S.forget_caches()
        self.assertEqual((threads._live_index().get(self.sid) or {}).get("thread"), self.tid)
        self.assertEqual([t["thread"] for t in threads._live_threads()], [self.tid])

    def test_a_retirement_an_older_sminos_writes_beside_this_one_is_said_again_of_this_home(self):
        self.begin()
        self.sync()
        self.move()
        self.sync()
        self.sync()
        self.at("mb")
        with mock.patch.object(S, "home_number", return_value=0):
            S.lifecycle(self.p, self.sid, "retired", reason="retire", by="x")
        S.forget_caches()
        self.assertEqual(S._memberships(S.log_read(self.p))[0][self.sid], "joined", "it names no home")
        self.reconcile()
        self.reconcile()
        said = [e for e in self.own(self.sid) if e["kind"] == "retired"]
        self.assertEqual([(e.get("home"), e["reason"], e["by"], e["thread"]) for e in said],
                         [(None, "retire", "x", self.tid), (1, "retire", "x", self.tid)])
        self.assertEqual(S._memberships(S.log_read(self.p))[0][self.sid], "retired")

    def retired_meanwhile(self, home):
        """Its events went up before the `moved` was taken, and it retires before that is heard."""
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        H.let_up(self.sid, OP)
        self.up("mb")
        with mock.patch.object(S, "home_number", return_value=home):
            S.lifecycle(self.p, self.sid, "retired", reason="retire", by="x")
        S.forget_caches()
        joined = next(e for e in self.own(self.sid) if e["writer"].startswith("mb/") and e["kind"] == "joined")
        S.write_json(marker.path_of(self.sid), dict(marker.read(self.sid), after=joined["ts"]))
        time.sleep(0.002)
        H.rejoin(self.p, self.sid, joined)   # a clock behind the old home's says it again
        for _ in range(2):
            self.sync()
        self.at("mb")
        self.assertTrue(H.moved_seen(self.sid, OP)["seen"])
        self.sync()
        for m in ("ma", "mb"):
            with self.on(m):
                self.assertEqual(S._memberships(S.log_read(self.p))[0][self.sid], "retired", m)

    def test_nothing_said_again_of_a_session_undoes_its_retirement(self):
        self.retired_meanwhile(1)

    def test_nor_one_an_older_sminos_wrote(self):
        self.retired_meanwhile(0)

    def test_a_retirement_is_said_again_once_however_often_it_is_looked_at(self):
        self.retired_meanwhile(1)
        self.at("mb")
        first = next(e for e in self.own(self.sid) if e["kind"] == "joined" and e["writer"].startswith("mb/"))
        S.write_json(marker.path_of(self.sid), dict(marker.read(self.sid), after=first["ts"]))
        before = len(self.own(self.sid))
        for _ in range(4):
            S.forget_caches()
            time.sleep(0.002)
            H.rejoin(self.p, self.sid, first)
        self.assertEqual(len(self.own(self.sid)), before)

    def test_what_the_hub_refused_is_not_forgotten_while_its_own_events_do_not_read(self):
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        H.let_up(self.sid, OP)
        self.up("mb")
        self.up("ma")
        real = S._own_events

        def torn(*a, unread=None, **k):
            if unread is not None:
                unread.append("x.jsonl")
            return []
        H._LIFECYCLE.clear()
        with mock.patch.object(S, "_own_events", torn):
            H._lifecycle(self.p, self.sid)
            with self.assertRaisesRegex(H.Refused, "cannot be read"):
                self.down("mb")
        self.assertIs(S._own_events, real)
        self.at("mb")
        self.assertEqual(marker.read(self.sid)["late"], [1])
        self.assertTrue(H._lifecycle(self.p, self.sid), "an unread file is kept for no answer")
        self.down("mb")
        self.assertEqual([e["kind"] for e in self.own(self.sid) if threads.home_of(e) == 1
                          and e["writer"].startswith("mb/")].count("joined"), 2)

    def test_evidence_that_does_not_read_keeps_it_from_being_stopped(self):
        self.begin()
        arrival = S.sibling_module("sminos_arrival")
        path = arrival._path(self.sid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        S.write_json(path, {**arrival._empty(), "v": 1})
        os.chmod(path, 0)
        with self.assertRaisesRegex(H.Refused, "cannot be read"):
            H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.assertEqual(marker.read(self.sid), {})
        os.chmod(path, 0o600)

    def test_a_retirement_written_while_its_joined_is_said_again_stands(self):
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        real, once = S.own_stream, []

        def late(p, sid):
            if not once:
                once.append(1)
                S.lifecycle(p, sid, "retired", reason="retire", by="x")
            return real(p, sid)
        with mock.patch.object(S, "own_stream", late):
            H._state_again(self.p, self.sid, marker.read(self.sid))
        S.forget_caches()
        self.assertEqual([e["kind"] for e in self.own(self.sid)][-1], "retired")

    def test_what_is_written_of_who_may_reach_it_before_the_cut_keeps_it_here(self):
        """The last check has passed: a setter that was at work, or came before the cut, is heard all the same."""
        records_of, vis = S.records_module(), S.sibling_module("sminos_visibility")

        def begun():
            self.begin()
            self.sync()
            H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
            self.stops()
        real = H._mark

        def cutting(change):
            def mark(sid, m):
                if m.get("cut") and not marker.read(sid).get("cut"):
                    change()
                return real(sid, m)
            return mock.patch.object(H, "_mark", mark)
        for change, why in (
                (lambda: records_of.set_policy(self.sid, lambda a, s: ("private", s)), "who may reach it was changed"),
                (lambda: records_of.add_owner(self.sid, "0" * 32, {"action": "record.owners"}), "owners of its own"),
                (lambda: records_of.set_controller(self.sid, "B"), "lane B")):
            begun()
            with cutting(change), self.assertRaisesRegex(H.Refused, why):
                H.export(self.sid, OP)
            H.retake(self.sid, OP)
            H.release(self.sid, OP)
        begun()
        path = records_of.record_path(self.sid)
        with mock.patch.object(records_of, "read", return_value=None), \
                cutting(lambda: S._write_record(path, {**records_of.read_strictly(self.sid), "access": "private"})), \
                self.assertRaisesRegex(H.Refused, "who may reach it was changed"):
            H.export(self.sid, OP)
        H.retake(self.sid, OP)
        H.release(self.sid, OP)
        begun()
        path = records_of.record_path(self.sid)
        inside, go = threading.Event(), threading.Event()

        def slow():   # it looked at the marker before the cut, and writes after it
            with vis._locked(), records_of._locked():
                rec = records_of.read(self.sid)
                inside.set()
                go.wait(10)
                time.sleep(0.5)
                S._write_record(path, {**rec, "access": "private"})
        t = threading.Thread(target=slow)
        t.start()
        inside.wait(10)
        with cutting(go.set), self.assertRaisesRegex(H.Refused, "who may reach it was changed"):
            H.export(self.sid, OP)
        t.join()

    def test_what_cannot_be_read_is_not_taken_for_nothing(self):
        self.begin()
        self.sync()
        self.asked = tasks.assign_for(self.sid, "blocking", "T", "b", key="k")
        self.say_to(self.sid, "m-0")
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        writer = S.writer_path(self.p, S.writer_id(self.sender))
        arrival = S.sibling_module("sminos_arrival")
        ledger = arrival._path(self.sid)
        os.makedirs(os.path.dirname(ledger), exist_ok=True)
        S.write_json(ledger, {**arrival._empty(), "v": 1})
        bridge = os.path.join(S.root(), "bridge", self.sid + ".json")
        os.makedirs(os.path.dirname(bridge), exist_ok=True)
        S.write_json(bridge, {"delivered": {}})
        for path, why in ((writer, "log of .* cannot be read"), (ledger, "handed to it cannot be read"),
                          (tasks.state_path(), "tasks it asked for cannot be read")):
            os.chmod(path, 0)
            S.forget_caches()
            S._LOG_FILES.clear()
            try:
                with self.assertRaisesRegex(H.Refused, why):
                    H.export(self.sid, OP)
            finally:
                os.chmod(path, 0o600)
        with open(tasks.state_path()) as f:
            whole = f.read()
        with open(tasks.state_path(), "w") as f:
            f.write("{")
        self.assertIn("the tasks it asked for cannot be read", " ".join(H.check(self.sid)["refuse"]))
        with open(tasks.state_path(), "w") as f:
            f.write(whole)
        torn = os.path.join(S.engine_dirs()[0], "sessions", "%d.json" % os.getpid())
        with open(torn, "w") as f:
            f.write('{"sess')
        with mock.patch.object(H, "RECORD_WAIT", 0.0):
            with self.assertRaisesRegex(H.Refused, "cannot be told"):
                H.export(self.sid, OP)
            self.assertIn("cannot be told", " ".join(H.check(self.sid, op=OP)["refuse"]))
        os.unlink(torn)
        self.assertEqual(H.export(self.sid, OP)["open_tasks"][0]["id"], self.asked)
        with mock.patch("builtins.open", side_effect=OSError(24, "too many")), self.assertRaises(H.Refused):
            H.bundle(OP)

    def test_a_process_that_came_since_the_check_keeps_the_earlier_stays_records_where_they_are(self):
        self.begin()
        self.sync()
        self.move()
        self.sync()
        self.at("mb")
        H.hold(self.sid, "op-2", {"machine": "ma", "ref": "r"})
        self.stops()
        H.export(self.sid, "op-2")
        self.carry("op-2", "mb", "ma")
        self.at("ma")
        self.restarted("bg")
        with self.assertRaisesRegex(H.Refused, "runs on this machine"):
            H.install(self.sid, "op-2")
        self.assertEqual(marker.read(self.sid)["state"], "away")

    @mock.patch.object(S, "export_host")   # the positions here are of no transcript
    def test_what_it_exported_is_known_where_it_lives_and_an_earlier_stays_is_not(self, _):
        self.begin()
        self.sync()
        path = {m: os.path.join(self.logs[m].home, "cursors", "export", self.sid + ".json") for m in ("ma", "mb")}

        def at(m):
            with open(path[m]) as f:
                return json.load(f)["offset"]
        for m, n in (("ma", 10), ("mb", 5)):
            os.makedirs(os.path.dirname(path[m]), exist_ok=True)
            S.write_json(path[m], {"uuid": "u", "offset": n})
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, OP)
        self.carry()
        self.at("mb")
        H.install(self.sid, OP)
        self.assertEqual(at("mb"), 10)
        H.uninstall(self.sid, OP)
        self.assertEqual(at("mb"), 5)
        H.install(self.sid, OP)
        self.at("ma")
        H.transfer(self.sid, OP)
        self.assertFalse(os.path.exists(path["ma"]))
        self.at("mb")
        H.arrived(self.sid, OP)
        S.write_json(path["mb"], {"uuid": "v", "offset": 90})
        self.restarted("bg")
        self.move("op-2", "mb", "ma")
        self.assertEqual(at("ma"), 90)

    def test_what_it_sent_its_human_in_the_turn_it_was_stopped_in_is_sent_once(self):
        self.begin()
        self.sync()
        path = S.transcript_now(self.sid)

        def row(kind, content, uid):
            with open(path, "a") as f:
                f.write(json.dumps({"type": kind, "uuid": uid, "sessionId": self.sid, "timestamp": S.now(ms=True),
                                    "message": {"role": kind, "content": content}}) + "\n")

        def sends(n):
            row("assistant", [{"type": "tool_use", "id": "t%d" % n, "name": S.MESSAGE_TOOLS[0],
                               "input": {"text": "h-%d" % n}}], "a%d" % n)
            row("user", [{"type": "tool_result", "tool_use_id": "t%d" % n, "content": "ok"}], "r%d" % n)

        def sent(m):
            with self.on(m):
                return [e["text"] for e in self.own(self.sid) + S.host_events_of(self.p, self.sid)
                        if e["kind"] == "message"]
        S.position_init(self.p, self.sid, path)
        sends(0)
        S.export_host(self.p, self.sid, path, "alpha")
        self.assertEqual(S._position_load(self.p, self.sid)["uuid"], "r0", "past the result that ended the turn")
        sends(1)
        self.move()
        self.assertEqual((sent("ma"), S._position_load(self.p, self.sid)["uuid"]), (["h-0", "h-1"], "r1"))
        path = S.transcript_now(self.sid)
        sends(2)
        S.export_host(self.p, self.sid, path, "alpha")
        self.assertEqual(sent("mb"), ["h-2"])

    def test_a_sheet_goes_with_the_session_that_keeps_it_whichever_session_it_is_asked_for_by(self):
        self.begin()
        first = str(uuid.uuid4())
        rec = sheet.record_dir(first)
        os.makedirs(rec)
        S.write_json(os.path.join(rec, "state.json"), {"v": 1, "session": first, "keeper": self.sid,
                                                       "formerKeepers": [first], "keeperGen": 1})
        self.assertEqual(sheet.keeper_of({"session": first, "keeper": self.sid}), self.sid)
        with sheet.Lock(first):
            pass
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        with sheet.Lock(first):
            pass
        self.stops()
        H._mark(self.sid, {**marker.read(self.sid), "cut": S.now(ms=True)})
        with self.assertRaises(sheet.Busy), sheet.Lock(first):
            pass
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sheet.append(first, [], exact=True)
        with self.assertRaises(sheet.Busy):
            sheet.project_log(first)
        with sheet._log_lock(first), sheet.Lock(first):   # one that began before takes off what it wrote
            pass
        with H.at_work(self.sid), sheet.Lock(first):
            pass

    def test_a_task_about_mail_it_had_not_read_is_withdrawn_when_it_leaves(self):
        self.begin()
        arrival = S.sibling_module("sminos_arrival")
        tid = tasks.assign_for(self.sid, "needed", "T", "b", key="op:stuck")
        self.assertEqual(tasks.assign_for(self.sid, "needed", "T", "b", key="op:stuck"), tid, "once for one key")
        self.assertNotEqual(tasks.assign_for(self.sid, "needed", "T", "b", key="op:hub"), tid)
        os.makedirs(arrival.home(), exist_ok=True)
        S.write_json(arrival._path(self.sid), {**arrival._empty(), "v": 1, "told": {"task": tid}})
        self.sync()
        self.move()
        self.at("ma")
        self.assertEqual(tasks.read_state()["tasks"][tid]["state"], "withdrawn")

    def test_let_go_of_with_the_marker_alone(self):
        self.begin()
        self.say_to(self.sid, "m-0")
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, OP)
        H.shutil.rmtree(H.folder(OP))
        self.restarted()
        H.release(self.sid, OP)
        self.tick()
        self.assertEqual((self.got(), marker.read(self.sid)), (["m-0"], {}))


class Mail(Two):
    def test_a_channels_messages_follow_and_its_set_is_stated_from_the_new_home(self):
        self.begin()
        self.channel()
        self.assertEqual(channels.change(self.tid, DESK, "add", self.sid).state, "applied")
        self.sync()

        def says(text):
            S.log_append(S.known_project(DESK), S.writer_id(self.sender), "say", **{
                "from": "peer", "thread": str(uuid.uuid4()), "text": text,
                "to": [{"session": self.sid, "alias": "alpha", "thread": self.tid}]})
            S.forget_caches()

        def passes():
            S.forget_caches()
            channels.deliver(S.known_project(DESK))
        for n in range(3):
            says("m-%d" % n)
        passes()
        self.assertEqual(self.got(), ["m-0", "m-1", "m-2"])
        self.read(self.sid, 1)
        self.sync()
        self.move()
        self.at("ma")
        says("m-3")
        passes()
        self.sync()
        self.at("ma")                     # its new home has said nothing yet, then its `joined` alone
        self.assertEqual((self.member(self.sid).machine, self.member(self.sid).channels), ("mb", (DESK,)))
        self.sync()
        self.at("ma")
        self.assertEqual([e["kind"] for e in S.log_read(self.p) if e["writer"] == "mb/" + self.sid
                          and e["kind"] in ("joined", "channels")], ["joined"])
        self.assertEqual(self.member(self.sid).channels, (DESK,))
        self.at("mb")
        self.assertEqual((channels.channels_of(self.sid), self.member(self.sid).channels), ((DESK,), (DESK,)))
        self.reconcile()
        passes()
        self.assertEqual(self.got(), ["m-1", "m-2", "m-3"])
        kinds = [e["kind"] for e in self.own(self.sid) if e["writer"].startswith("mb/")]
        self.assertEqual((kinds[0], kinds.count("channels")), ("joined", 1), "after its joined: %r" % (kinds,))
        self.reconcile()
        self.assertEqual([e["kind"] for e in self.own(self.sid)].count("channels"), 1, "said once at its new home")
        self.assertEqual(self.member(self.sid).channels, (DESK,))
        self.sync()
        self.at("ma")
        self.assertEqual(self.member(self.sid).channels, (DESK,))

    def test_a_subagents_message_is_looked_for_in_its_own_conversation_and_in_mains(self):
        self.begin()
        folder = os.path.join(os.path.dirname(S.transcript_now(self.sid)), self.sid, "subagents")
        os.makedirs(folder)
        to = [{"session": self.sid, "alias": "alpha", "agent": AGENT}]
        w = S.writer_id(self.sender)
        held, by_main, lost = (S.log_append(self.p, w, "say", **{
            "from": "peer", "to": to, "text": S.agent_label(AGENT) + "\n" + t}) for t in ("m-0", "m-1", "m-2"))
        with open(os.path.join(folder, "agent-%s.jsonl" % AGENT), "w") as f:
            f.write(json.dumps({"type": "user", "isSidechain": True, "agentId": AGENT, "sessionId": self.sid,
                                "origin": {"kind": "peer"}, "message": {"role": "user", "content": frame(
                                    self.p, dict(held, text="m-0"))}}) + "\n")
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(json.dumps({"type": "attachment", "sessionId": self.sid, "attachment": {
                "type": "queued_command", "prompt": "x", "origin": {"kind": "peer", "body": frame(
                    self.p, by_main)}}}) + "\n")
        S.write_json(S.project_path(self.p, "delivered", self.sid + ".json"), {w: {"settled": 3, "pending": None,
                                                                                  "attempts": 0}})
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        self.assertEqual(H.export(self.sid, OP)["owed"], [{"project": self.p.id, "writer": w, "seq": lost["seq"],
                                                           "name": landing.key_of(lost),
                                                           "agent": AGENT}])

    def test_the_new_home_waits_for_what_the_old_one_held(self):
        """Another machine's message the source held at the cut has not come here yet: a later one waits for it."""
        self.begin()
        self.sync()
        first = self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.sync()
        self.say_to(self.sid, "m-1")
        self.tick()
        self.assertEqual(self.got(), [])
        self.assertTrue(H.behind(self.p, self.sid))
        with open(S.writer_path(self.p, FAR), "a") as f:
            f.write(json.dumps(first) + "\n")
        self.tick()
        self.assertEqual(self.got(), ["m-0", "m-1"])

    def test_the_next_home_waits_for_what_the_last_one_never_came_to_hold(self):
        self.begin()
        self.sync()
        first = self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.sync()
        with self.on("ma"):               # what the first one held is gone from it too
            os.unlink(S.writer_path(self.p, FAR))
        real = H._compared

        def comes_late(*a):               # the hub brings it while the second move compares
            out = real(*a)
            with open(S.writer_path(self.p, FAR), "a") as f:
                f.write(json.dumps(first) + "\n")
            return out
        with mock.patch.object(H, "_compared", comes_late):
            self.move("op-2", "mb", "ma")
        self.sync()
        self.say_to(self.sid, "m-1")
        self.tick()
        self.assertEqual(self.got(), [])
        with open(S.writer_path(self.p, FAR), "a") as f:
            f.write(json.dumps(first) + "\n")
        self.tick()
        self.assertEqual(self.got(), ["m-0", "m-1"])

    def test_what_never_comes_holds_the_later_ones_no_longer_than_half_an_hour(self):
        self.begin()
        self.sync()
        self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.assertEqual(H.arrived(self.sid, OP)["behind"], [self.p.name])
        self.sync()
        self.say_to(self.sid, "m-1")
        path = marker.path_of(self.sid)
        S.write_json(path, dict(marker.read(self.sid), since=time.time() - H.FRONTIER_WAIT - 1))
        self.tick()
        self.assertEqual(self.got(), ["m-1"])

    def test_a_later_home_waits_too_for_what_an_earlier_one_went_on_without(self):
        self.begin()
        self.sync()
        first = self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.sync()
        S.write_json(marker.path_of(self.sid), dict(marker.read(self.sid), since=time.time() - H.FRONTIER_WAIT - 1))
        self.assertFalse(H.behind(self.p, self.sid))
        with self.on("ma"):
            os.unlink(S.writer_path(self.p, FAR))
        self.move("op-2", "mb", "ma")
        self.assertEqual(marker.read(self.sid)["frontier"], {self.p.id: {FAR: first["seq"]}})
        self.assertTrue(H.behind(self.p, self.sid))

    def test_a_log_read_before_the_missing_message_came_is_not_delivered_from(self):
        self.begin()
        self.sync()
        first = self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.sync()
        self.say_to(self.sid, "m-1")
        logs = members.Logs()
        logs.sync(self.p)
        before = logs.delivery(self.p.home, self.sid)
        with open(S.writer_path(self.p, FAR), "a") as f:
            f.write(json.dumps(first) + "\n")
        S.forget_caches()
        S.deliver_next(self.p, self.member(self.sid), log=before)
        self.assertEqual(self.got(), ["m-0", "m-1"])

    def test_one_that_comes_while_the_choice_is_made_waits_for_the_next(self):
        self.begin()
        self.sync()
        first = self.say_to(self.sid, "m-0", writer=FAR, verified={"signer": {"kind": "machine", "keyId": "k"}})
        self.move()
        self.sync()
        self.say_to(self.sid, "m-1")
        real = S._delivery_choice

        def meanwhile(*a):
            out = real(*a)
            with open(S.writer_path(self.p, FAR), "a") as f:
                f.write(json.dumps(first) + "\n")
            return out
        with mock.patch.object(S, "_delivery_choice", meanwhile):
            S.deliver_next(self.p, self.member(self.sid))
        self.assertEqual(self.got(), [])
        self.tick()
        self.assertEqual(self.got(), ["m-0", "m-1"])

    def test_nothing_waits_while_its_agents_are_revived_and_all_of_it_comes_then(self):
        self.begin()
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.say_to(self.sid, "m-0")
        self.stops()
        H.export(self.sid, OP)
        self.carry()
        with self.on("mb"):
            H.install(self.sid, OP)
            self.restarted()
        H.transfer(self.sid, OP)
        self.at("mb")
        H.arrived(self.sid, OP, mail=False)
        self.sync()
        self.tick()
        self.assertEqual((self.got(), len(self.owed_to(self.sid))), ([], 1))
        self.assertEqual(self.member(self.sid).machine, "mb")
        H.arrived(self.sid, OP)
        self.tick()
        self.assertEqual(self.got(), ["m-0"])


class Hub(Two):
    """What the hub says of the move, and what goes up before and after."""

    def test_the_source_hears_that_its_moved_was_taken(self):
        self.begin()
        self.sync()
        self.move()
        self.at("ma")
        self.assertEqual(H.transferred(self.sid, OP)["state"], "waiting")
        self.assertEqual([sid for sid, _, _ in H.untaken()], [self.sid])
        self.up("ma")
        self.assertEqual(H.untaken(), [])
        self.assertEqual(H.transferred(self.sid, OP)["state"], "taken")
        os.unlink(os.path.join(self.p.home, S.UPLINK_STATE))
        self.assertEqual(H.transferred(self.sid, OP)["state"], "taken", "said once, it stays")

    def test_a_refused_moved_is_written_again_and_the_destinations_events_go_up_after_it(self):
        self.begin()
        self.sync()
        self.bound[self.sid] = ("mz", 0)          # the hub holds it for another machine: it withholds what comes
        self.move()
        self.sync()
        with self.on("ma"):
            self.assertEqual(H.transferred(self.sid, OP)["state"], "refused")
        self.at("mb")
        self.assertEqual(H.held_from(self.p, self.sid), {})
        self.assertFalse(H.moved_seen(self.sid, OP)["seen"], "what the hub refused is nowhere but at the source")
        self.bound[self.sid] = ("ma", 0)
        with self.on("ma"):
            H.transfer(self.sid, OP)
            self.assertEqual([e["kind"] for e in self.own(self.sid)].count("moved"), 2)
            H.transfer(self.sid, OP)
            self.assertEqual([e["kind"] for e in self.own(self.sid)].count("moved"), 2, "once for each refusal")
            self.up("ma")
            self.assertEqual(H.transferred(self.sid, OP)["state"], "taken")
        self.sync()
        self.assertTrue(H.moved_seen(self.sid, OP)["seen"])
        self.assertIsNone(H.held_from(self.p, self.sid))
        self.sync()
        mine = self.hub[self.p.id, "mb/" + self.sid]
        self.assertEqual((mine[0]["kind"], mine[0]["home"]), ("joined", 1))

    def test_let_up_its_events_go_as_they_are_and_are_stated_again_once_the_moved_is_heard(self):
        self.begin()
        self.sync()
        self.move()
        self.up("mb")
        self.assertNotIn((self.p.id, "mb/" + self.sid), {k for k, v in self.hub.items() if v})
        self.at("mb")
        S.lifecycle(self.p, self.sid, "state", state="idle", machine="mb")
        H.let_up(self.sid, OP)
        self.up("mb")
        self.assertEqual([e["kind"] for e in self.hub[self.p.id, "mb/" + self.sid]], ["void", "void"])
        with mock.patch.object(S, "_append", side_effect=OSError("full")), self.assertRaises(H.Refused):
            self.sync()
        with self.on("mb"):
            self.assertEqual(marker.read(self.sid)["late"], [1], "still to be said again")
        self.sync()
        self.at("mb")
        self.assertTrue(H.moved_seen(self.sid, OP)["seen"])
        self.up("mb")
        self.assertEqual([(e["kind"], e.get("state")) for e in self.hub[self.p.id, "mb/" + self.sid]][2:],
                         [("joined", None), ("state", "idle")])

    def test_the_uplink_keeps_the_sessions_own_events_until_the_moved_is_heard(self):
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        self.say_to(self.sid, "m-9")              # another writer's of this machine: it does not wait
        hl = hublog.HubLog(self.p, {"key": None, "machine": "mb"})
        hl.on_have({"t": "have", "project": self.p.id, "have": {}, "stream": "s"})
        w = "mb/" + self.sid

        def drawn():
            hl.undraw()
            return {e["writer"] for f, _ in hl.uploads() for e in f["events"]}
        self.assertNotIn(w, drawn())
        self.assertIn(S.writer_id(self.sender), drawn())
        self.sync()
        H.moved_seen(self.sid, OP)
        self.assertIn(w, drawn())

    def test_what_it_says_to_an_audience_waits_too_though_it_names_no_home(self):
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        private = S.stream_writer("mb/" + self.sid, ["m1"])
        S.keep_stream(self.p, private, ["m1"])
        for w in (private, "mb/" + self.sid):
            S.log_append(self.p, w, "say", **{"from": "alpha", "text": "x", "to": [
                {"session": self.sender, "alias": "peer"}]})
        hl = hublog.HubLog(self.p, {"key": None, "machine": "mb"})
        hl.on_have({"t": "have", "project": self.p.id, "have": {}, "stream": "s"})
        hl.sent[private] = 0
        self.assertEqual([e["writer"] for f, _ in hl.uploads() for e in f["events"]], [])
        self.assertFalse(hl.owes_upload())
        self.move("op-2", "mb", "ma")     # on, and back, before the hub heard of either: each stay waits for its own
        self.move("op-3", "ma", "mb")
        S.log_append(self.p, private, "say", **{"from": "alpha", "text": "y", "to": []})
        plain = [(e["writer"], e["seq"]) for e in self.own(self.sid)
                 if e["writer"] == "mb/" + self.sid and threads.home_of(e) < 3]
        path = marker.path_of(self.sid)
        S.write_json(path, dict(marker.read(self.sid), awaits=[3]))
        audience.keep_capabilities(["moved"])
        os.makedirs(os.path.dirname(S.org_path()), exist_ok=True)
        S.write_json(S.org_path(), {"hub_takes_moved": True})
        S.forget_caches()
        hl.undraw()
        self.assertEqual(sorted((e["writer"], e["seq"]) for f, _ in hl.uploads() for e in f["events"]),
                         sorted([*plain, (private, 1)]), "all of the first stay, and none of this one")

    def test_a_moved_stays_here_until_the_endpoint_and_the_hub_say_they_take_one(self):
        self.begin()
        self.sync()
        self.move()
        self.at("ma")
        hl = hublog.HubLog(self.p, {"key": None, "machine": "ma"})
        hl.on_have({"t": "have", "project": self.p.id, "have": {}, "stream": "s"})

        def drawn():
            S.forget_caches()
            hl.undraw()
            return [e["kind"] for f, _ in hl.uploads() for e in f["events"] if e["writer"] == "ma/" + self.sid]
        self.assertEqual(("moved" in drawn(), "joined" in drawn()), (False, True))
        audience.keep_capabilities(["moved"])
        os.makedirs(os.path.dirname(S.org_path()), exist_ok=True)
        S.write_json(S.org_path(), {"hub_connected": True})
        self.assertNotIn("moved", drawn())
        S.write_json(S.org_path(), {"hub_takes_moved": True})
        self.assertIn("moved", drawn())


class Judged(Two):
    """What of its mail is owed again, by what was handed over and what its conversations hold."""

    def held(self):
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()

    def owed(self):
        self.held()
        return [x["seq"] for x in H.export(self.sid, OP)["owed"]]

    def test_a_frame_quoted_in_a_message_is_no_delivery_of_the_one_it_names(self):
        self.begin()
        w = S.writer_id(self.sender)
        head = "[sminos chat %s %s from x → @you]" % (self.p.name, S.event_ref({"writer": w, "seq": 2}))
        self.say_to(self.sid, "look at this\n\n%s\nm-9 a sample" % head)
        self.tick()
        self.read(self.sid)
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.say_to(self.sid, "m-1")
        self.stops()
        self.assertEqual([x["seq"] for x in H.export(self.sid, OP)["owed"]], [2])

    def test_a_row_that_opens_with_other_words_delivers_nothing_it_quotes(self):
        self.begin()
        e = self.say_to(self.sid, "m-0")
        S.write_json(S.project_path(self.p, "delivered", self.sid + ".json"), {e["writer"]: S._entry(1)})
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(json.dumps({"type": "attachment", "sessionId": self.sid, "attachment": {
                "type": "queued_command", "prompt": "x", "origin": {
                    "kind": "peer", "body": "What came of this?\n\n" + frame(self.p, e)}}}) + "\n")
            press = "[sminos chat work ma/press:4 from human → @you]\n"
            for before in ("[sminos example]", press + "see this"):
                f.write(json.dumps({"type": "attachment", "sessionId": self.sid, "attachment": {
                    "type": "queued_command", "prompt": "x", "origin": {
                        "kind": "peer", "body": before + "\n\n" + frame(self.p, e)}}}) + "\n")
        self.assertEqual(self.owed(), [1])

    def test_a_persons_reply_is_given_by_the_gate_since_no_log_holds_it(self):
        self.begin()
        e = self.say_to(self.sid, "m-0")
        press = dict(e, kind="human", writer="ma/press", press={"key": "k", "at": "x"}, **{"from": "human"})
        self.assertTrue(S.reply_event(press))
        ours, theirs = S.frame_of(self.p, e), S.frame_of(self.p, press, words=True)
        self.assertEqual((landing.frame_name(ours), landing.frame_name(theirs)), (landing.key_of(e), ""))
        self.held()
        with self.assertRaises(H.Refused):
            H.owed_again(self.sid, OP)
        self.say_to(self.sid, "m-1", to=[{"session": self.sid, "alias": "alpha", "agent": AGENT}])
        H.export(self.sid, OP)
        self.carry()
        owed = [{"name": landing.key_of(e), "agent": ""}, {"name": S.event_ref(dict(e, seq=2)), "agent": AGENT}]
        with self.on("mb"):
            H.install(self.sid, OP)
            self.assertEqual(H.owed_again(self.sid, OP), owed)
        H.retake(self.sid, OP)
        self.assertEqual(H.owed_again(self.sid, OP), owed)
        left = S.sibling_module("sminos_move_parts").gate._not_sminos({"caught": [{"text": ours}, {"text": theirs}],
                                                                       "unread": [{"text": theirs}], "loops": []})
        self.assertEqual((left["caught"], left["unread"]), ([{"text": theirs}], [{"text": theirs}]))

    def test_the_bridge_takes_again_what_is_owed_again(self):
        """Its marks of what it took travel in its kept state, and would drop a second copy."""
        self.begin()
        path = os.path.join(S.root(), "bridge", self.sid + ".json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        w = S.writer_id(self.sender)
        for n in range(3):
            self.say_to(self.sid, "m-%d" % n)
        self.tick()
        self.read(self.sid, 1)
        slot = S.carry_slot(self.sid, {"writer": w, "seq": 2})
        pid = self.p.id

        def marks(*more):
            return {"override": None, "delivered": {pid + "/" + w: 3, "other": 7, **{pid + "/" + s: 2 for s in more}}}
        S.write_json(path, marks(slot))
        left = {pid + "/" + w: 3, "other": 7, pid + "/" + slot: 1}
        self.held()
        self.assertEqual([x["seq"] for x in H.export(self.sid, OP)["owed"]], [2, 3])
        with open(os.path.join(H.bundle_dir(OP), "files", "bridge", self.sid + ".json")) as f:
            self.assertEqual(json.load(f)["delivered"], left)
        H.retake(self.sid, OP)
        with open(path) as f:
            self.assertEqual(json.load(f), {"override": None, "delivered": left})
        in_channel = mock.Mock(p=self.p, session=self.sid, thread={"thread": self.tid}, key=self.tid)
        asked = []
        with mock.patch.object(control, "post_command", lambda _s, body, *_: asked.append(body["key"]) or None):
            control.deliver("s", pid, {"writer": w, "seq": 2}, "t", thread=self.tid)
        self.assertEqual(list(H._again(in_channel, {w: S._entry(1)}, [{"writer": w, "seq": 2}])),
                         ["%s/%s" % (asked[0]["project"], asked[0]["writer"])], "the bridge's own name for it")
        self.assertEqual(H._again(mock.Mock(p=self.p, session=self.sid, thread=None), {w: S._entry(1)},
                                  [{"writer": w, "seq": 3}, {"writer": w, "seq": 2}]), {pid + "/" + w: 2})
        S.write_json(path, marks())
        H._unhand(path, {pid + "/" + w: 2})
        with open(path) as f:
            self.assertEqual(json.load(f)["delivered"], {pid + "/" + w: 1, "other": 7})

    def test_two_messages_read_in_one_push_are_both_read(self):
        self.begin()
        one, two = self.say_to(self.sid, "m-0"), self.say_to(self.sid, "m-1")
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(json.dumps({"type": "attachment", "sessionId": self.sid, "attachment": {
                "type": "queued_command", "prompt": "x", "origin": {
                    "kind": "peer", "body": frame(self.p, one) + "\n\n" + frame(self.p, two)}}}) + "\n")
        self.assertEqual(self.owed(), [])

    def test_an_old_message_handed_over_just_now_and_not_read_is_owed(self):
        self.begin()
        S.log_append(self.p, S.writer_id(self.sender), "say", **{
            "from": "peer", "to": [{"session": self.sid, "alias": "alpha"}], "text": "m-0",
            "ts": "2026-01-01T00:00:00.000Z"})
        self.tick()
        self.assertEqual(self.got(), ["m-0"])
        self.assertEqual(self.owed(), [1])

    def test_one_inherited_from_an_earlier_session_and_not_read_is_owed_and_delivered(self):
        self.begin()
        old = str(uuid.uuid4())
        e = S.log_append(self.p, S.writer_id(self.sender), "say", **{
            "from": "peer", "to": [{"session": old, "alias": "alpha"}], "text": "m-0"})
        path = S.project_path(self.p, "delivered", self.sid + ".json")
        S.write_json(path, {S.carry_slot(old, e): S._entry(0, e["seq"])})
        H._carry(self.sid)
        self.tick()
        self.assertEqual(self.got(), ["m-0"])
        self.sync()
        self.move()
        self.sync()
        self.tick()
        self.assertEqual(self.got(), ["m-0"])

    def test_one_inherited_and_bound_to_the_machine_it_was_sent_on_comes_along(self):
        self.begin()
        old = str(uuid.uuid4())
        e = S.log_append(self.p, S.writer_id(self.sender), "say", **{
            "from": "peer", "to": [{"session": old, "alias": "alpha", "instance": S.instance_id()}], "text": "m-0"})
        S.write_json(S.project_path(self.p, "delivered", self.sid + ".json"),
                     {S.carry_slot(old, e): S._entry(0, e["seq"])})
        H._carry(self.sid)
        self.sync()
        self.move()
        self.sync()
        record = S.delivered_load(self.p, self.sid)
        logs = members.Logs()
        logs.sync(self.p)
        self.assertEqual([x["text"] for x in logs.delivery(self.p.home, self.sid, {old}).owed(self.sid, record)], ["m-0"])
        self.assertEqual([x["text"] for x in S.delivery_addressees(self.p, S.log_read(self.p))[self.sid]], ["m-0"])
        self.tick()
        self.assertEqual(self.got(), ["m-0"])
        self.move("op-2", "mb", "ma")
        self.sync()
        self.tick()
        self.assertEqual(self.got(), ["m-0"], "not read there: owed again back here")

    def test_one_bound_to_the_machine_it_left_goes_on_to_the_job_that_continues_it(self):
        self.begin()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.say_to(self.sid, "m-0", to=[{"session": self.sid, "alias": "alpha", "instance": S.instance_id()}])
        H.release(self.sid, OP)
        self.sync()
        self.move()
        self.sync()
        job = str(uuid.uuid4())
        self.assertTrue(handoff.transfer(self.p, self.sid, job))
        S.forget_caches()
        self.assertEqual([e["text"] for e in S._owed(S.log_read(self.p), job, S.delivered_load(self.p, job))], ["m-0"])

    def test_a_message_that_shares_its_short_name_with_another_is_not_settled_by_it(self):
        """Each audience stream of a writer numbers its own."""
        self.begin()
        w = S.writer_id(self.sender)
        e = self.say_to(self.sid, "m-0")
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(json.dumps({"type": "attachment", "sessionId": self.sid, "attachment": {
                "type": "queued_command", "prompt": "x", "origin": {
                    "kind": "peer", "body": frame(self.p, dict(e, text="said to others"))}}}) + "\n")
        S.write_json(S.project_path(self.p, "delivered", self.sid + ".json"), {w: S._entry(1)})
        self.assertEqual(self.owed(), [1])

    def test_what_a_bridge_may_have_taken_for_a_subagent_is_noted_and_takes_no_place_of_other_notes(self):
        self.begin()
        os.makedirs(os.path.dirname(control.B.endpoint(self.sid)), exist_ok=True)
        open(control.B.endpoint(self.sid), "w").close()
        first = self.say_to(self.sid, "m-0")
        handoff.note(self.p, self.sid, [first])
        to = [{"session": self.sid, "alias": "alpha", "agent": AGENT}]
        e = self.say_to(self.sid, "m-1", to=to)
        with mock.patch.object(control, "post_command", lambda *a: (504, {"error": "no answer"})), \
                self.assertRaises(S.SendFailed):
            control.deliver_agent(self.sid, AGENT, "m-1", project=self.p, event=e)
        self.assertIn((e["writer"], e["seq"]), handoff.handed(self.p, self.sid))
        for n in range(3000):
            handoff.note_agent(self.p, self.sid, {"writer": e["writer"], "seq": 100 + n})
        self.assertTrue(handoff.pushed(self.p, self.sid, first))
        self.assertIn((e["writer"], 3099), handoff.handed(self.p, self.sid))
        self.assertLess(os.path.getsize(handoff._agents_path(self.p, self.sid)), 70000)

    def test_what_a_bridge_at_rest_does_not_take_stays_owed_and_goes_by_the_same_way_later(self):
        """Its gate is shut while its agents are brought back, whatever the marker allows by then."""
        self.begin()
        os.makedirs(os.path.dirname(control.B.endpoint(self.sid)), exist_ok=True)
        open(control.B.endpoint(self.sid), "w").close()
        answer, told = [(200, {"ok": False, "code": "moving", "error": "it is being moved"})], []

        def post(sock, body, *_):
            told.append(body["op"])
            return answer[0]
        e = self.say_to(self.sid, "m-0", to=[{"session": self.sid, "alias": "alpha", "agent": AGENT}])
        with mock.patch.object(control, "post_command", post):
            self.tick()
            self.assertEqual((told, self.got()), (["peer-tell"], []), "to nobody, main included")
            entry = S._delivery(S.delivered_load(self.p, self.sid), e["writer"])
            self.assertEqual((entry["settled"], entry.get("pushed"), entry["attempts"]), (0, None, 0))
            answer[0] = 200, {"ok": True}
            for _ in range(2):
                self.tick()
            self.assertEqual((told, self.got()), (["peer-tell"] * 2, []))
            answer[0] = 200, {"ok": False, "code": "moving", "error": "it is being moved"}
            with self.assertRaises(S.PushHeld) as held:
                control.deliver(self.sid, self.p.id, e, "x")
            self.assertEqual(S.hold_why(held.exception.outcome()), "move")

    def test_a_subagents_message_its_queue_lost_is_told_it_again_where_the_session_lives_now(self):
        self.begin()
        self.sync()
        folder = os.path.join(os.path.dirname(S.transcript_now(self.sid)), self.sid, "subagents")
        os.makedirs(folder)
        open(os.path.join(folder, "agent-%s.jsonl" % AGENT), "w").close()
        told = []

        def post(sock, body, *_):
            if body["op"] == "peer-tell":
                told.append((body["agentId"], [x for x in body["text"].split("\n") if x.startswith("m-")]))
            return 200, {"ok": True}

        def bridged():
            os.makedirs(os.path.dirname(control.B.endpoint(self.sid)), exist_ok=True)
            open(control.B.endpoint(self.sid), "w").close()
        with mock.patch.object(control, "post_command", post):
            bridged()
            for n in range(2):
                self.say_to(self.sid, "m-%d" % n, to=[{"session": self.sid, "alias": "alpha", "agent": AGENT}])
            for _ in range(3):
                self.tick()
            self.assertEqual(told, [(AGENT, ["m-0"]), (AGENT, ["m-1"])])
            self.move()
            bridged()
            self.sync()
            for _ in range(3):
                self.tick()
            self.assertEqual(told[2:], [(AGENT, ["m-0"]), (AGENT, ["m-1"])])
            self.assertEqual(self.got(), [])

    def test_one_bound_to_the_machine_it_was_sent_on_is_owed_after_the_move_by_the_daemons_index_too(self):
        self.begin()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.say_to(self.sid, "m-0", to=[{"session": self.sid, "alias": "alpha", "instance": S.instance_id()}])
        H.release(self.sid, OP)
        self.sync()
        self.move()
        self.sync()
        logs = members.Logs()
        logs.sync(self.p)
        self.assertIn(self.sid, logs.delivery(self.p.home).recipients())
        self.assertEqual([e["text"] for e in logs.delivery(self.p.home, self.sid).owed(self.sid, {})], ["m-0"])
        self.assertTrue(logs.addressed_past(self.p.home, self.sid, {}))


class CutAgain(Two):
    """What a caller that ended at the wrong moment, or a pass that ran in between, finds."""

    def gated(self, op=OP):
        H.hold(self.sid, op, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, op)
        self.carry(op)
        with self.on("mb"):
            H.install(self.sid, op)

    def test_the_destination_hears_no_commit_in_a_move_the_source_can_still_undo(self):
        self.begin()
        self.sync()
        self.gated()
        with self.on("mb"):
            self.assertFalse(H.moved_seen(self.sid, OP)["seen"])
        H.transfer(self.sid, OP)
        with self.on("mb"):
            self.assertFalse(H.moved_seen(self.sid, OP)["seen"])
        self.sync()
        with self.on("mb"):
            self.assertTrue(H.moved_seen(self.sid, OP)["seen"], "the source's own word, in the log")
            self.assertFalse(H.moved_seen(self.sid, "op-2")["seen"])

    def test_there_and_back_and_there_before_the_hub_heard_anything(self):
        self.begin()
        self.sync()
        self.move()
        self.move("op-2", "mb", "ma")
        self.move("op-3", "ma", "mb")
        self.at("ma")
        self.assertEqual([H.transferred(self.sid, op)["state"] for op in (OP, "op-3")], ["waiting"] * 2)
        for _ in range(4):
            self.sync()
        self.assertEqual(self.bound[self.sid], ("mb", 3))
        self.assertEqual([e["kind"] for v in self.hub.values() for e in v if e["kind"] == "void"], [])
        self.at("ma")
        self.assertEqual([H.transferred(self.sid, op)["state"] for op in (OP, "op-3")], ["taken"] * 2)
        self.assertEqual(H.untaken(), [])
        self.at("mb")
        self.assertEqual(H.transferred(self.sid, "op-2")["state"], "taken")
        self.assertNotIn("awaits", marker.read(self.sid))

    def test_taking_it_off_the_destination_again_leaves_there_what_was_put_back(self):
        self.begin()
        with self.on("mb"):
            path = S.project_path(self.p, "delivered", self.sid + ".json")
            S.write_json(path, {"mb/x": {"settled": 9}})
        self.gated()
        with self.on("mb"):
            with mock.patch.object(H, "_unmark", side_effect=OSError("ended here")), self.assertRaises(OSError):
                H.uninstall(self.sid, OP)
            H.uninstall(self.sid, OP)
            with open(path) as f:
                self.assertEqual(json.load(f), {"mb/x": {"settled": 9}})
            self.assertEqual(marker.read(self.sid), {})

    def test_an_undo_asked_for_again_after_all_of_it_was_done(self):
        self.begin()
        self.gated()
        H.retake(self.sid, OP)
        self.restarted()
        H.release(self.sid, OP)
        self.assertEqual(H.retake(self.sid, OP), {"back": True})
        with self.assertRaises(H.Refused):
            H.retake(self.sid, "op-2")

    def test_a_moved_written_again_and_not_noted_is_the_one_that_counts(self):
        self.begin()
        self.sync()
        self.bound[self.sid] = ("mz", 0)
        self.move()
        self.sync()
        self.at("ma")
        self.bound[self.sid] = ("ma", 0)
        with mock.patch.object(H, "_mark", side_effect=OSError("ended here")), self.assertRaises(OSError):
            H.transfer(self.sid, OP)
        self.assertEqual([x["moved"]["seq"] for _, x, _ in H.untaken()],
                         [e["seq"] for e in self.own(self.sid) if e["kind"] == "moved"][-1:], "what is asked after")
        self.up("ma")
        last = [e["seq"] for e in self.own(self.sid) if e["kind"] == "moved"][-1]
        self.assertNotEqual(marker.read(self.sid)["moved"]["seq"], last)
        H.transfer(self.sid, OP)
        self.assertEqual([e["kind"] for e in self.own(self.sid)].count("moved"), 2)
        self.assertEqual(H.transferred(self.sid, OP)["state"], "taken")

    def test_its_member_frame_is_kept_before_anybody_can_read_that_it_moved(self):
        self.begin()
        self.sync()
        self.gated()
        real = H._moves

        def cut(*a):
            real(*a)
            raise OSError("ended here")
        with mock.patch.object(H, "_moves", cut), self.assertRaises(OSError):
            H.transfer(self.sid, OP)
        self.assertFalse(self.member(self.sid).local)
        [(sid, x, here)] = H.untaken()
        self.assertEqual((sid, x["member"]["session"], here), (self.sid, self.sid, False))

    def test_no_sweep_takes_a_transcript_out_of_its_place_for_the_sessions_end(self):
        self.begin()
        kept = os.path.join(S.root(), "sessions", self.sid + ".json")
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        S.write_json(kept, {"project": self.p.id})
        bridge = os.path.join(S.root(), "bridge", self.sid + ".json")
        os.makedirs(os.path.dirname(bridge), exist_ok=True)
        S.write_json(bridge, {})
        os.utime(bridge, (1, 1))
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        t = S.transcript_now(self.sid)
        os.rename(t, t + ".away")
        S.forget_caches()
        self.daemon.sweep_overrides()
        self.daemon.sweep_bridges()
        self.assertTrue(os.path.exists(kept) and os.path.exists(bridge))

    def test_an_arrival_said_again_changes_no_record(self):
        self.begin()
        self.sync()
        self.move()
        self.at("mb")
        path = records.record_path(self.sid)
        real = S.write_json

        def write(p, *a, **kw):
            self.assertNotEqual(p, path)
            return real(p, *a, **kw)
        with mock.patch.object(S, "write_json", write):
            H.arrived(self.sid, OP)


class Uplinked(Two):
    """The uplink of the machine a session left, before and after the hub took its move."""

    def link(self, caps=("moved",)):
        link = fed_link.link({"org": "org-1", "hub": "h", "machine": "ma", "key": None}, {})
        self.addCleanup(link.close)
        link.generation = 1
        link.log_lane = link.session_lane = Lane()
        link.takes_moved = "moved" in caps
        return link

    def test_it_stays_among_the_sources_members_until_the_hub_took_its_move(self):
        self.begin()
        records.establish(self.sid, records.default_provenance())
        self.reconcile()
        self.sync()
        self.move()
        self.at("ma")
        self.assertEqual(marker.read(self.sid)["address"], self.p.name + "/alpha")
        saved = marker.read(self.sid)["member"]
        self.assertEqual((saved["session"], saved["project"]), (self.sid, self.p.id))
        link = self.link()

        def published():
            link.session_lane.sent.clear()
            fed_link.members(link)
            return [f for f in link.session_lane.sent if f["t"] == "member" and f["session"] == self.sid]
        sent = published()
        self.assertEqual([f.get("gone") for f in sent], [None])
        self.assertEqual(sent[0]["alias"], saved["alias"])
        self.assertEqual(published(), [], "as before: nothing again")
        self.up("ma")
        self.assertEqual([f.get("gone") for f in published()], [True])

    def test_the_hubs_have_is_asked_for_until_it_says_what_became_of_the_move(self):
        self.begin()
        self.sync()
        self.move()
        self.at("ma")
        link = self.link()
        hl = link.logs[self.p.id] = hublog.HubLog(self.p, {"key": None, "machine": "ma"})
        link.opened.add(self.p.id)
        at = marker.read(self.sid)["moved"]
        link.confirm_moves(100.0)
        self.assertEqual(link.move_asks, {}, "it did not go up yet")
        hl.sent[at["writer"]] = at["seq"]
        link.confirm_moves(100.0)
        self.assertEqual(link.log_lane.sent, [])
        for now, asked in ((102.0, 0), (103.0, 1), (108.0, 1), (109.0, 2), (120.9, 2), (121.0, 3)):
            link.confirm_moves(now)
            self.assertEqual([f["t"] for f in link.log_lane.sent], ["hello"] * asked, now)
        self.up("ma")
        link.confirm_moves(1000.0)
        self.assertEqual((len(link.log_lane.sent), link.move_asks), (3, {}))

    def test_a_move_heard_while_its_own_step_is_at_work_is_looked_at_again_and_not_waited_for(self):
        self.begin()
        self.sync()
        self.move()
        with mock.patch.object(H, "awaiting", return_value=[]):   # the rig's own look, not yet
            self.sync()
        self.at("mb")
        link = self.link()
        link.logs[self.p.id] = hublog.HubLog(self.p, {"key": None, "machine": "mb"})
        link.opened.add(self.p.id)
        with S.flocked(os.path.join(marker.folder(), self.sid + ".lock")):
            began = time.monotonic()
            self.assertEqual(link.hear_moves(), set())
            self.assertLess(time.monotonic() - began, 3)
        self.assertIsNotNone(link.hear_again)
        self.assertEqual((link.hear_moves(), link.hear_again), ({self.p.id}, None))

    def test_what_a_session_left_here_is_read_again_only_once_it_changed(self):
        self.begin()
        self.sync()
        self.move()
        self.at("ma")
        self.assertEqual(len(H.untaken()), 1)
        with mock.patch.object(S, "_own_events", side_effect=AssertionError("read again")):
            self.assertEqual(len(H.untaken()), 1)
        S.lifecycle(self.p, self.sid, "moved", home=1, to={"machine": "mb", "ref": "r"}, op=OP)
        with H.at_work(self.sid):
            S.lifecycle(self.p, self.sid, "moved", home=1, to={"machine": "mb", "ref": "r"}, op=OP)
        self.assertEqual(H.untaken()[0][1]["moved"]["seq"], [e["seq"] for e in self.own(self.sid)][-1])

    def test_snapshots_carry_each_move_the_hub_took_where_the_endpoint_asked_for_them(self):
        self.begin()
        self.sync()
        self.move()
        self.sync()
        self.move("op-2", "mb", "ma")
        self.sync()
        self.at("ma")
        hl = hublog.HubLog(self.p, {"key": None, "machine": "ma"})

        def kinds(moved):
            return [(e["writer"].split("/")[0], e["kind"]) for e in uplink.snapshot_page(hl, None, moved)[0]
                    if e["kind"] in ("joined", "moved")]
        self.assertEqual(kinds(False), [("mb", "joined")])
        self.assertEqual(kinds(True), [("ma", "moved"), ("mb", "joined"), ("mb", "moved")])
        path = os.path.join(self.p.home, S.UPLINK_STATE)
        w = "ma/" + self.sid
        seq = next(e["seq"] for e in self.own(self.sid) if e["kind"] == "moved")
        with open(path) as f:
            state = json.load(f)
        state["withheld"] = {w: [seq]}
        S.write_json(path, state)
        self.assertEqual(kinds(True), [("mb", "joined"), ("mb", "moved")], "the hub kept it where it was")


class Family(Two):
    def test_what_a_move_owes_here_and_could_not_do_is_done_at_a_later_look(self):
        self.begin()
        self.sync()
        with mock.patch.object(records, "spawner_went", side_effect=S.LockBusy("busy")):
            self.move()
        for m in ("ma", "mb"):
            self.at(m)
            self.assertEqual(marker.read(self.sid)["owes"], ["children"])
        went = []
        with mock.patch.object(records, "spawner_went", went.append):
            H.owing()
            H.owing()
        self.assertEqual(went, [self.sid])
        self.assertFalse({"owes", "said"} & set(marker.read(self.sid)))

    """Who started whom, once one of them lives on another machine: said with its machine, from either end."""

    def setUp(self):
        super().setUp()
        self.begin()
        self.other, self.other_proc = self.opened("beta", inbox=True)
        for m in ("mb", "ma"):
            with self.on(m):
                for sid in (self.sid, self.other):   # the endpoint's word of each: the whole org may see it
                    d = audience._held_for_write()
                    d.setdefault("sessions", {})[sid] = {"owners": ["m1"], "members": None, "policyRev": 0}
                    audience._write_audiences(d)

    def started(self, child, spawner):
        path = records.record_path(child)
        with open(path) as f:
            rec = json.load(f)
        S.write_json(path, {**rec, "source": "launch", "basis": "launch",
                            "origin": {"kind": "sminos-spawn", "spawnerSession": spawner}})
        self.reconcile()

    def edge(self, child, org=True):
        S.forget_caches()
        row = next(S.member_json(m, self.p, private=not org) for m in S.view_of(self.p).members if m.session == child)
        return (row["origin"] or {}).get("spawnerSession"), row["by_machine"]

    def test_a_child_that_stays_names_the_machine_its_parent_lives_on_now(self):
        self.started(self.other, self.sid)
        self.assertEqual(self.edge(self.other), (self.sid, None))
        self.sync()
        self.move()
        self.at("ma")
        self.tick()
        self.assertEqual((self.edge(self.other), self.edge(self.other, org=False)), ((self.sid, "mb"),) * 2)
        last = [e for e in self.own(self.other) if e["kind"] == "joined"][-1]
        self.assertEqual((last["origin"]["spawnerSession"], last["by_machine"]), (self.sid, "mb"), "and publishes it")
        self.sync()
        self.sync()
        self.at("mb")
        self.assertEqual(self.edge(self.other), (self.sid, "mb"))
        self.move("op-2", "mb", "ma")
        self.at("ma")
        self.tick()
        self.assertEqual(self.edge(self.other), (self.sid, None), "back beside it, as it was")

    def test_a_child_that_stays_names_the_machine_its_parent_went_on_to_from_there(self):
        self.started(self.other, self.sid)
        self.sync()
        self.move()
        self.sync()
        self.sync()
        self.at("ma")
        self.tick()
        joined = next(e for e in S.log_read(self.p) if e["writer"] == "mb/" + self.sid)
        with open(S.writer_path(self.p, "mb/" + self.sid), "a") as f:
            f.write(json.dumps({**{k: joined[k] for k in ("session", "verified", "writer", "v") if k in joined},
                                "kind": "moved", "seq": joined["seq"] + 1, "home": 2, "ts": S.now(ms=True),
                                "id": str(uuid.uuid4()), "op": "op-2", "to": {"machine": "mc", "ref": "r"}}) + "\n")
        S.forget_caches()
        self.tick()
        self.assertEqual(self.edge(self.other), (self.sid, "mc"))
        self.assertIn("lives on mc", marker.silent(self.sid))
        last = [e for e in self.own(self.other) if e["kind"] == "joined"][-1]
        self.assertEqual((last["origin"]["spawnerSession"], last["by_machine"]), (self.sid, "mc"))

    def test_a_child_that_moved_names_the_machine_its_parent_stayed_on(self):
        self.started(self.sid, self.other)
        self.sync()
        self.move()
        self.sync()
        self.at("mb")
        self.assertEqual(self.edge(self.sid), (self.other, "ma"))
        joined = [e for e in self.own(self.sid) if e["writer"].startswith("mb/")][0]
        self.assertEqual((joined["origin"]["spawnerSession"], joined["by_machine"]), (self.other, "ma"))
        self.move("op-2", "mb", "ma")
        self.at("ma")
        self.assertEqual(self.edge(self.sid), (self.other, None))
        self.assertEqual(records.read(self.sid)["origin"]["spawnerSession"], self.other)

    def test_every_listing_of_the_machine_it_left_shows_it_once_and_not_as_its_own(self):
        self.sync()
        self.move()
        self.sync()
        self.sync()
        with self.on("mb"):
            for more in ((), ("ended",)):
                if more:
                    S.lifecycle(self.p, self.sid, "retired", reason="ended")
                    self.sync()
                self.at("ma")
                for argv in ([], ["--all"], ["--stopped"], ["--org"], ["--org", "--all"]):
                    S.forget_caches()
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                        S.main(["list", "--project", self.p.id, "--json", *argv])
                    rows = [(r["machine"], r["local"]) for r in json.loads(out.getvalue())
                            if r["session"] == self.sid]
                    self.assertIn(rows, ([("mb", False)], [] if more else None), (argv, more))
                self.at("mb")


class Board(Two):
    """The Task Board of the machine the asker left (it stays there, with its tasks)."""

    t, ok = telling.Board.t, telling.Board.ok

    def asked(self, *more):
        out = self.ok("assign", "--class", "blocking", "--title", "T", "--body-file", "-", *more, session=self.sid,
                      stdin="b\n")
        return out.split()[0]

    def test_the_answer_to_a_task_reaches_its_asker_where_it_lives_now_and_the_asking_subagent_too(self):
        self.begin()
        one, two = self.asked(), self.asked("--asker-agent", AGENT, "--asker-name", "rev")
        self.sync()
        self.move()
        self.sync()
        with self.on("mb"):
            self.assertIn("a blocking task open on the Task Board of ma", H.asked_elsewhere(self.tid) or "")
            self.assertIn("Task Board of ma", S.sibling_module("sminos_tasks").keeps(self.tid, 3 * 86400) or "")
        self.at("ma")
        self.assertIn("mb", self.ok("show", one))
        for tid in (one, two):
            self.ok("done", tid)
        notices = [e for e in S.log_read(self.p) if e.get("notice") == "tasks"]
        self.assertEqual([(e["to"][0]["session"], e["to"][0].get("agent")) for e in notices],
                         [(self.sid, None), (self.sid, AGENT)])
        self.sync()
        self.at("mb")
        told = []
        os.makedirs(os.path.dirname(control.B.endpoint(self.sid)), exist_ok=True)
        open(control.B.endpoint(self.sid), "w").close()
        with mock.patch.object(control, "post_command", lambda _s, body, *_: told.append(body) or (200, {"ok": True})):
            for _ in range(3):
                self.tick()
        self.assertEqual([(b["op"], b["agentId"]) for b in told if b["op"] == "peer-tell"], [("peer-tell", AGENT)])
        self.assertEqual(len(self.inbox(self.sid)), 1, "the session's own")
        self.assertIsNone(H.asked_elsewhere(self.tid), "that board's notices say they are closed")

    def test_a_task_of_this_machines_own_board_keeps_it_no_longer_than_that_board_does(self):
        """There and back: what came along names a task here, whose notice here names none."""
        self.begin()
        one, two = self.asked(), self.asked()
        self.sync()
        self.move()
        self.sync()
        self.move("op-2", "mb", "ma")
        self.sync()
        self.at("ma")
        self.assertIn("blocking", tasks.keeps(self.tid, 3 * 86400) or "")
        H.hold(self.sid, "op-3", {"machine": "mb", "ref": "r"})
        self.stops()
        self.assertEqual([t["id"] for t in H.export(self.sid, "op-3")["open_tasks"]], [one, two])
        H.retake(self.sid, "op-3")
        H.release(self.sid, "op-3")
        self.restarted("bg")
        for tid in (one, two):
            self.ok("done", tid, "--no-wake")
        self.assertIsNone(tasks.keeps(self.tid, 3 * 86400))
        self.assertEqual(H._tasks(self.sid, threads.get(self.tid), marker.read(self.sid)), [])

    def test_an_outcome_kept_for_its_next_start_goes_after_it_though_the_board_was_busy_as_it_left(self):
        self.begin()
        self.ok("assign", "--class", "needed", "--title", "N", "--body-file", "-", session=self.sid, stdin="b\n")
        self.stops()
        self.ok("done", "t1")
        tid = "t1"
        self.restarted()

        def sent():
            return (tasks.read_state()["tasks"][tid]["outcomes"][0].get("send") or {}).get("state")
        self.sync()
        with mock.patch.object(tasks, "step", side_effect=tasks.Refused(1, "busy")):
            self.move()
        self.sync()
        with self.on("mb"):   # its thread goes on in another session there before the board is asked again
            job = str(uuid.uuid4())
            S.lifecycle(self.p, job, "joined", alias="alpha", name_source="user", thread=self.tid, machine="mb")
            S.lifecycle(self.p, self.sid, "retired", reason="continued", to=job, thread=self.tid)
        self.sync()
        self.at("ma")
        self.assertIsNone(sent())
        self.assertEqual(marker.read(self.sid)["owes"], ["board"])
        H.owing()
        self.assertEqual(sent(), "sent")
        self.assertNotIn("owes", marker.read(self.sid))

    def test_a_notice_the_log_did_not_take_is_tried_again_and_goes_once(self):
        self.begin()
        tid = self.asked()
        self.sync()
        self.move()
        self.sync()
        self.at("ma")

        def send():
            return tasks.read_state()["tasks"][tid]["outcomes"][0]["send"]

        def notices():
            S.forget_caches()
            return [e for e in S.log_read(self.p) if e.get("notice") == "tasks"]
        with mock.patch.object(S, "say_appends", side_effect=OSError("full")):
            self.ok("done", tid)
        self.assertEqual((send()["state"], notices()), ("due", []))
        os.chmod(marker.path_of(self.sid), 0)
        marker._READ.clear()
        tasks.resolve_due(older=-1)
        self.assertEqual((send()["state"], notices()), ("due", []), "where it lives cannot be read")
        os.chmod(marker.path_of(self.sid), 0o600)
        real = tasks.step
        with mock.patch.object(tasks, "step", side_effect=OSError("ended here")):
            self.assertEqual(len(tasks.resolve_due(older=-1)), 1)
        self.assertIs(tasks.step, real)
        self.assertEqual((send()["state"], len(notices())), ("due", 1))
        self.assertEqual(tasks.resolve_due(older=-1), [])
        self.assertEqual((send()["state"], len(notices())), ("sent", 1), "the one the log holds")

    def test_a_notice_waits_for_the_session_its_asker_goes_on_in_there(self):
        self.begin()
        tid = self.asked()
        self.sync()
        self.move()
        self.sync()
        self.sync()
        with self.on("mb"):
            S.lifecycle(self.p, self.sid, "retired", reason="continued", to=str(uuid.uuid4()), thread=self.tid)
        self.sync()
        self.at("ma")
        self.ok("done", tid)

        def send():
            return tasks.read_state()["tasks"][tid]["outcomes"][0]["send"]
        self.assertEqual(send()["state"], "due")
        with mock.patch.object(tasks, "clock", return_value=time.time() + 2 * 86400):
            tasks.resolve_due(older=-1)
        self.assertEqual((send()["state"], send()["why"]), ("none", "not-addressable"))

    def test_a_task_asked_before_a_hand_off_goes_to_the_session_its_thread_left_in(self):
        self.begin()
        tid = self.asked()
        first = self.sid
        job, proc = self.live(inbox=True, kind="bg")
        self.transcript(job)
        t = threads.get(self.tid)
        path = threads._human_path(self.tid)
        S.write_json(path, {**t, "current": job, "sessions": [first, job]})
        S.write_json(records.record_path(job), {**records.read(first), "session": job})
        S.lifecycle(self.p, job, "joined", alias="alpha", name_source="user", thread=self.tid, machine="ma")
        S.lifecycle(self.p, first, "retired", reason="continued", to=job, thread=self.tid)
        self.sid, self.proc = job, proc
        self.sync()
        self.move()
        self.sync()
        self.at("ma")
        S.forget_caches()
        self.assertEqual(tasks._resolved(tasks.read_state(), {"session": first, "thread": self.tid})[:2],
                         (job, self.tid))
        self.assertEqual(tasks._link({"session": first, "thread": self.tid}), (job, self.tid, True))
        self.ok("done", tid)
        self.assertEqual([e["to"][0]["session"] for e in S.log_read(self.p) if e.get("notice") == "tasks"], [job])

    def test_every_open_task_it_asked_for_is_named_with_its_board_and_only_a_blocking_one_keeps_it(self):
        self.begin()
        self.ok("assign", "--class", "needed", "--title", "N", "--body-file", "-", session=self.sid, stdin="b\n")
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        got = H.export(self.sid, OP)
        self.assertEqual((got["tasks"], [(t["title"], t["on"]) for t in got["open_tasks"]]), ([], [("N", "ma")]))
        self.carry()
        with self.on("mb"):
            H.install(self.sid, OP)
            self.restarted("bg")
        H.transfer(self.sid, OP)
        self.at("mb")
        H.arrived(self.sid, OP)
        self.assertIsNone(H.asked_elsewhere(self.tid))
        self.ok("assign", "--class", "blocking", "--title", "B", "--body-file", "-", session=self.sid, stdin="b\n")
        H.hold(self.sid, "op-2", {"machine": "ma", "ref": "r"})
        self.stops()
        self.assertEqual([(t["title"], t["on"]) for t in H.export(self.sid, "op-2")["open_tasks"]],
                         [("N", "ma"), ("B", "mb")])

    def test_its_thread_is_kept_no_longer_than_a_month_for_a_board_that_never_answers(self):
        self.begin()
        self.asked()
        self.sync()
        self.move()
        with self.on("mb"):
            now = time.time()
            self.assertTrue(H.asked_elsewhere(self.tid, now + 29 * 86400))
            self.assertIsNone(H.asked_elsewhere(self.tid, now + 31 * 86400))


class Words(Two):
    """A person's reply on the machine the session left."""

    def test_it_is_taken_there_and_passed_on_once(self):
        self.begin()
        self.sync()
        self.move()
        self.sync()
        self.at("ma")
        project, t, alias = words_act.resolve(self.sid)
        self.assertEqual((project.id, t, alias), (self.p.id, None, "alpha"))
        for word, kind in (("words", "human"), ("peer", "say")):
            key = str(uuid.uuid4())
            with doors.Door("words").held():
                r = words.publish(self.p, self.sid, key, "m-" + word, {"at": "2026-12-27T00:00:00.000Z", "proof": "A"},
                                  alias, None)
            S.forget_caches()
            S.deliver_reply(r["key"], word)
            self.assertEqual((words.read(key).get("settled") or {}).get("outcome"), "sent")
            self.assertEqual(H.pass_on(self.p, r, word), "sent", "asked again: the log holds it already")
            sent = [e for e in S.log_read(self.p) if e.get(H.PASSED, {}).get("key") == key]
            self.assertEqual([(e["kind"], e["text"], e["to"][0]["session"]) for e in sent],
                             [(kind, "m-" + word, self.sid)])
        self.sync()
        self.at("mb")
        self.tick()
        self.assertEqual(self.got(), ["m-words", "m-peer"])

    def test_a_reply_to_a_session_that_ended_there_goes_to_no_other(self):
        self.begin()
        self.sync()
        self.move()
        self.sync()
        self.sync()
        self.at("mb")
        after = str(uuid.uuid4())
        S.lifecycle(self.p, after, "joined", alias="alpha", name_source="user", thread=self.tid, machine="mb")
        S.lifecycle(self.p, self.sid, "retired", reason="replaced", thread=self.tid)
        self.sync()
        self.at("ma")
        self.assertEqual(H.now_at(self.sid), after)
        self.assertIn("has gone on in another session", words_act.resolve(self.sid))
        key = str(uuid.uuid4())
        with doors.Door("words").held():
            words.publish(self.p, self.sid, key, "m-0", {"at": "2026-12-27T00:00:00.000Z", "proof": "A"}, "alpha", None)
        S.forget_caches()
        S.deliver_reply(key, "words")
        self.assertEqual(words.read(key)["settled"]["outcome"], "ended")
        self.assertEqual([e for e in S.log_read(self.p) if e.get(H.PASSED)], [])
        self.assertEqual(tasks._link({"session": self.sid, "thread": self.tid}), (after, self.tid, True))
        with self.on("mb"):
            S.lifecycle(self.p, after, "retired", reason="ended", thread=self.tid)
        self.sync()
        self.assertEqual(tasks._link({"session": self.sid, "thread": self.tid})[2], False, "nobody lives there now")

    def test_a_reply_waits_while_the_log_cannot_be_read(self):
        self.begin()
        self.sync()
        self.move()
        self.at("ma")
        key = str(uuid.uuid4())
        with doors.Door("words").held():
            words.publish(self.p, self.sid, key, "m-0", {"at": "2026-12-27T00:00:00.000Z", "proof": "A"}, "alpha", None)
        path = S.writer_path(self.p, "ma/" + self.sid)
        os.chmod(path, 0)
        S.forget_caches()
        with self.assertRaises(S.PositionsUnread):
            words_act.resolve(self.sid)
        S.deliver_reply(key, "words")
        self.assertIsNone(words.read(key).get("settled"))
        os.chmod(path, 0o600)
        S.forget_caches()
        S.deliver_reply(key, "words")
        self.assertEqual(words.read(key)["settled"]["outcome"], "sent")

    def test_one_that_waits_while_it_is_moved_is_passed_on_after(self):
        self.begin()
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        key = str(uuid.uuid4())
        with doors.Door("words").held():
            words.publish(self.p, self.sid, key, "m-0", {"at": "2026-12-27T00:00:00.000Z", "proof": "A"}, "alpha",
                          self.tid)
        S.forget_caches()
        S.deliver_reply(key, "words")
        self.assertIsNone(words.read(key).get("settled"))
        self.stops()
        H.export(self.sid, OP)
        H.transfer(self.sid, OP)
        S.forget_caches()
        S.deliver_reply(key, "words")
        self.assertEqual(words.read(key)["settled"]["outcome"], "sent")

    def test_where_it_may_not_act_yet_no_answer_is_given(self):
        self.begin()
        self.sync()
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.stops()
        H.export(self.sid, OP)
        self.carry()
        self.at("mb")
        H.install(self.sid, OP)
        with self.assertRaises(S.PositionsUnread):
            words_act.resolve(self.sid)


class Older(Two):
    """A sminos from before moves, on a third machine and beside this one."""

    def old(self, *argv):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        got = subprocess.run([sys.executable, "-B", os.path.join(self.scripts, "sminos.py"), *argv], cwd=self.root,
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        S.forget_caches()
        return got.stdout

    def test_it_shows_the_session_at_its_new_home_and_what_it_writes_beside_this_one_moves_nothing(self):
        self.scripts = task_delivery.old_sminos(self)
        self.begin()
        self.sync()
        self.move()
        self.sync()   # the moved, then what waited for it at the new home
        self.sync()
        self.env["mc"] = tuple(os.path.join(self.home, x) for x in ("hc", "sc"))
        for d in self.env["mc"]:
            os.makedirs(os.path.join(d, ".claude", "sessions"))
        self.at("mc")
        S.register_if_absent(S.make_project(self.p.id, "work", "", self.root, self.p.hub))
        self.logs["mc"] = self.p = S.known_project(self.p.id)
        self.down("mc")
        row = next(m for m in json.loads(self.old("list", "--json", "--project", self.p.id))
                   if m["session"] == self.sid)
        self.assertEqual(row["machine"], "mb")
        with self.on("mb"):
            at = marker.read(self.sid)["after"]
            said = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=1.5)
            later = said.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (said.microsecond // 1000)
            self.assertLess(at, later)     # as if the new home's clock were behind the old one's
            S.write_json(marker.path_of(self.sid), dict(marker.read(self.sid), after=later))
            self.reconcile()
            joins = len(self.joins(self.sid))
            time.sleep(1.6)
            self.reconcile()
            self.reconcile()
            self.assertEqual(len(self.joins(self.sid)), joins + 1, "said once more by a clock that has passed it")
        self.at("ma")
        self.live(sid=self.sid)          # a process of it by hand, and the older copy's passes over it
        self.old("list", "--json")
        self.end(self.proc)
        self.old("list", "--json")
        self.old("daemon", "tick")
        for m in ("ma", "mb"):
            self.sync()
            with self.on(m):
                self.assertEqual((self.member(self.sid).machine, self.member(self.sid).local), ("mb", m == "mb"))


class Checked(Two):
    def setUp(self):
        super().setUp()
        self.begin()
        self.peer_set(self.proc, kind="bg")
        self.reconcile()
        self.sync()
        for m in ("mb", "ma"):
            self.at(m)
            os.makedirs(os.path.dirname(rl10.identity_path()), exist_ok=True)
            S.write_json(rl10.identity_path(), {"org": "org-1", "hub": "h", "name": m, "former": {}, "ref": "r-" + m,
                                                "enrolled": "x"})
            audience.keep_capabilities(["moved", "channels"])
            S.write_json(S.org_path(), {"hub_takes_moved": True, "hub_connected": True})
        owners = mock.patch.object(audience, "machine_owners", return_value=["m1"])
        owners.start()
        self.addCleanup(owners.stop)

    def checked(self, **kw):
        S.forget_caches()
        return H.check(self.sid, {"machine": "mb"}, **kw)

    def test_a_session_as_any_other_can_move_and_both_ends_say_so(self):
        got = self.checked()
        self.assertEqual((got["refuse"], got["warn"]), ([], []))
        self.at("mb")
        self.assertEqual(H.check_there(json.loads(json.dumps(got["facts"])))["refuse"], [])

    def test_the_hubs_word_is_fetched_and_a_state_a_moment_old_is_no_reason(self):
        S.lifecycle(self.p, self.sid, "state", state="busy", machine="ma")
        self.assertEqual(self.checked()["refuse"], [], "the hub took what came before it")
        path = os.path.join(self.p.home, S.UPLINK_STATE)
        os.unlink(path)
        with mock.patch.object(H, "HAVE_WAIT", 0.3):
            self.assertEqual(["does not say yet" in x for x in self.checked()["refuse"]], [True])
            self.assertEqual((H.have_asked(), H.have_asked()), ([self.p.id], []))

        def answers(_):
            self.assertEqual(H.have_asked(), [self.p.id])
            self.up("ma")
        with mock.patch.object(H.time, "sleep", answers):
            self.assertEqual(self.checked()["refuse"], [])

    def test_what_refuses(self):
        def says(want, kw={}):
            got = self.checked(**kw)["refuse"]
            self.assertEqual([want in x for x in got], [True], (want, got))
        self.peer_set(self.proc, kind="interactive")
        says("open in a terminal")
        self.peer_set(self.proc, kind="bg")
        records.set_controller(self.sid, "B")
        says("lane B")
        records.set_controller(self.sid, "A")
        with mock.patch.object(audience, "advertised", return_value=False):
            says("it needs an update")
        S.write_json(S.org_path(), {"hub_connected": True})
        says("the hub does not take")
        S.write_json(S.org_path(), {"hub_takes_moved": True, "hub_connected": False})
        says("not connected to the hub")
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.assertEqual(self.checked(op=OP)["refuse"], [], "asked again at the cut: a link that is down is no reason")
        S.write_json(S.org_path(), {"hub_takes_moved": True, "hub_connected": True})
        self.assertEqual(len(self.checked(op="op-2")["refuse"]), 1, "another move of it")

    def test_the_owners_are_the_same_by_both_ends_word_and_are_asked_for_again_at_the_cut(self):
        def word(other, yes):
            S.write_json(S.org_path(), {"hub_takes_moved": True, "hub_connected": True, "machines": [
                {"name": other, "ref": "r-" + other, "retired": False, **({} if yes is None else {"owner_eligible": yes})}]})

        def said(ours, theirs, op=None):
            with mock.patch.object(audience, "machine_owners", return_value=None):
                word("mb", ours)
                facts = self.checked(**({"op": op} if op else {}))["facts"]
                self.assertEqual(facts["to"], {"machine": "mb", "ref": "r-mb"}, "the machine meant, not its name alone")
                with self.on("mb"):
                    word("ma", theirs)
                    return H.check_there(json.loads(json.dumps(facts)))["refuse"]
        self.assertEqual(said(True, True), [])
        for pair in ((True, False), (False, True)):
            self.assertEqual(["belongs to other people" in x for x in said(*pair)], [True], pair)
        for pair in ((None, True), (True, None), (None, None)):
            self.assertEqual(["cannot be told" in x for x in said(*pair)], [True], pair)
        H.hold(self.sid, OP, {"machine": "mb", "ref": "r"})
        self.assertEqual(["belongs to other people" in x for x in said(True, False, op=OP)], [True])

    def test_what_refuses_at_the_other_end(self):
        facts = self.checked()["facts"]
        self.at("mb")
        for change, want in (({"org": "org-2"}, "another organisation"),
                             ({"project": {"id": "x" * 8, "name": "deep"}}, "deep is not known"),
                             ({"channels": [{"id": DESK, "name": "desk"}]}, "the channel desk is not known"),
                             ({"owners": ["m2"]}, "belongs to other people")):
            got = H.check_there({**facts, **change})
            self.assertEqual([want in x for x in got["refuse"]], [True], (want, got))
        self.live(sid=self.sid)
        self.assertIn("a process of the session runs on mb", H.check_there(facts)["refuse"])


if __name__ == "__main__":
    unittest.main()
