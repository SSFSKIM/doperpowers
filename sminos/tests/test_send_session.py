#!/usr/bin/env python3
"""`sminos send --session <id> <target> <msg>`, and the id every send
prints (MAWS's docs/doperpowers/specs/2026-12-04-peer-sessions-design.md
§13 (d)): a send bound to a session of this machine, delivered only while
that session fills the target, checked under the seat's lifecycle lock;
refused with nothing recorded for a target another session fills, a session
that ended or is not here, and a session of another machine with the same
id; and the `id: <msg id>` line, the id the message's frame carries.

Hermetic: test_threads_stopped.Rig's machine (test_threads.Machine: its
own HOME and SMINOS_HOME, a local project, sessions whose engine records
name live `sleep`s), with inbox stand-ins for live sessions.

Run: python3 -B sminos/tests/test_send_session.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import subprocess
import sys
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import records  # noqa: E402
from test_threads_stopped import INBOX, Rig, sminos, wait_for  # noqa: E402

ID_LINE = re.compile(r"^id: ([0-9a-f]{8})$", re.M)
LANE_LINE = "recorded and held (held:lane): MAWS stopped the session to save memory; it gets this once MAWS runs it again"


class SendSession(Rig):
    def setUp(self):
        super().setUp()
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    def seed_seat(self, group, alias, sid, cwd=None):
        cwd = cwd or self.root
        seat_id = sid
        sminos.meta_set(seat_id, {
            "uuid": seat_id, "current": sid, "short": sid[:8], "name": alias, "alias": alias,
            "group": group, "role": "", "brief": "", "now": "", "note": "", "task": "",
            "cwd": cwd, "worktree": "", "model": "", "settings": "", "effort": "",
            "status": "working", "host": sminos.host_name(), "boot_id": sminos.boot_id(),
            "created": sminos.now(), "updated": sminos.now(), "turns": "1", "attempts": 1,
            "history": [],
        })
        proj = sminos.seat_project({"cwd": cwd, "group": group})
        sminos.threads_module().ensure(sid, seat=sminos.reload_seat(seat_id), project=proj)
        sminos.lifecycle(proj, sid, "joined",
                         **sminos.joined_fields(alias, "seat", cwd, "", "", seat_id, "", "seat", session=sid))
        sminos.forget_caches()
        return seat_id

    def seated(self):
        """A live seat with an inbox: (its session, its seat id)."""
        sid, _ = self.live(name="w", inbox=True)
        self.transcript(sid)
        seat_id = self.seed_seat("g", "w", sid, self.root)
        self.reconcile()
        return sid, seat_id

    def messages(self):
        """Every message event any log known here holds."""
        sminos.forget_caches()
        return [(p.id, e["writer"], e["seq"]) for p in sminos.known_projects() for e in sminos.log_read(p)
                if e["kind"] in ("say", "human")]

    def test_a_send_to_the_session_that_fills_the_seat_delivers_and_prints_its_id(self):
        sid, seat_id = self.seated()
        code, out = self.cli("send", "--session", sid, sid, "hello")
        self.assertEqual(code, 0, out)
        got = ID_LINE.findall(out)
        self.assertEqual(len(got), 1, out)
        frames = self.inbox(sid)
        self.assertEqual(len(frames), 1)
        self.assertIn("id=%s]" % got[0], frames[0], "the id printed is the one the frame carries")
        code, out = self.cli("send", "--session", sid, "g/w", "by its seat's name")
        self.assertEqual((code, len(ID_LINE.findall(out))), (0, 1), out)

    def test_a_seat_filled_again_since_takes_nothing(self):
        sid, seat_id = self.seated()
        sminos.meta_set(seat_id, {"current": str(uuidlib.uuid4())})   # retired and filled again
        before = self.messages()
        for target in (sid, seat_id, "g/w"):
            with self.subTest(target=target):
                code, out = self.cli("send", "--session", sid, target, "for the first")
                self.assertEqual(code, 4, out)
                self.assertNotRegex(out, ID_LINE)
        self.assertEqual(self.messages(), before, "nothing recorded")
        self.assertEqual(self.inbox(sid), [])

    def test_a_refill_between_the_lookup_and_the_lock_takes_nothing(self):
        sid, seat_id = self.seated()
        real = sminos.find_target

        def refilled(q):
            got = real(q)
            sminos.meta_set(seat_id, {"current": str(uuidlib.uuid4())})
            return got
        before = self.messages()
        with mock.patch.object(sminos, "find_target", side_effect=refilled):
            code, out = self.cli("send", "--session", sid, sid, "x")
        self.assertEqual(code, 4, out)
        self.assertIn("left seat g/w", out)
        self.assertEqual(self.messages(), before)

    def test_a_seatless_thread_gone_from_here_never_reaches_another_machines_session_of_its_id(self):
        gone = str(uuidlib.uuid4())
        writer = "far/" + gone
        path = sminos.writer_path(self.p, writer)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(json.dumps({"ts": sminos.now(ms=True), "writer": writer, "seq": 1, "kind": "joined",
                                "session": gone, "alias": "twin", "name_source": "user", "machine": "far",
                                "cwd": "/w", "worktree": "", "role": "", "seat": "", "by": "",
                                "session_kind": "interactive"}) + "\n")
        sminos.forget_caches()
        self.assertTrue(any(m.session == gone and not m.local for m in sminos.view_of(self.p).members))
        code, out = self.cli("say", "--to", "@" + gone, "unguarded")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.messages()), 1, "the unguarded send records it for that machine")
        before = self.messages()
        code, out = self.cli("send", "--session", gone, gone, "guarded")
        self.assertEqual(code, 4, out)
        self.assertIn("not a session of this machine", out)
        self.assertEqual(self.messages(), before, "nothing recorded in any log")

    def test_a_target_that_is_another_session_is_refused(self):
        sid, _ = self.seated()
        other, _ = self.opened(name="beta")
        before = self.messages()
        code, out = self.cli("send", "--session", other, sid, "x")
        self.assertEqual(code, 4, out)
        self.assertEqual(self.messages(), before)

    def test_the_seatless_thread_named_is_sent_to(self):
        sid, _ = self.opened(name="beta", inbox=True)
        code, out = self.cli("send", "--session", sid, sid, "hi")
        self.assertEqual(code, 0, out)
        got = ID_LINE.findall(out)
        self.assertEqual(len(got), 1, out)
        self.assertIn("id=%s]" % got[0], self.inbox(sid)[0])

    def test_a_session_whose_messages_are_held_holds_this_one_as_a_plain_send_would(self):
        """--session changes which session may take the message, never what becomes of it: a stopped thread's
        hold is the plain send's, its line, its exit and its owed entry, and nothing reaches an inbox."""
        sid, proc = self.opened(inbox=True)
        self.end(proc)
        self.reconcile()
        code, out = self.cli("send", "--session", sid, sid, "bound")
        self.assertEqual((code, len(ID_LINE.findall(out))), (0, 1), out)
        self.assertIn("recorded and held", out)
        code2, out2 = self.cli("say", "--to", "@" + sid, "via say")
        self.assertEqual(code2, 0, out2)
        self.assertIn("held", out2)
        self.assertEqual(len(self.owed_to(sid)), 2, "each owed to the session")
        self.assertEqual(self.inbox(sid), [])

    def test_a_session_maws_released_holds_it_held_lane_and_delivers_nothing(self):
        """A lane B session MAWS released (sminos_release, #711): send --session to it is held as a plain send to it
        is, `held:lane`, exit 0, owed to it and pushed nowhere."""
        sid, proc = self.live(name="bee", inbox=True)
        records.establish(sid, records.default_provenance())
        records.set_controller(sid, "B")
        self.transcript(sid)
        self.reconcile()
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        for argv in (("send", "--session", sid, "bee", "bound"),
                     ("send", "--session", sid, sid, "by its id")):
            with self.subTest(argv=argv):
                code, out = self.cli(*argv)
                self.assertEqual(code, 0, out)
                self.assertRegex(out, r"^recorded [^ ]+:\d+ for bee: %s\nid: [0-9a-f]{8}\n$" % re.escape(LANE_LINE))
        code, out = self.cli("say", "--to", "@bee", "via say")
        self.assertEqual(code, 0, out)
        self.assertIn(LANE_LINE, out)
        self.assertEqual(len(self.owed_to(sid)), 3, "each owed to the session")
        self.assertEqual(self.inbox(sid), [])

    def test_the_session_is_bound_to_this_installation_in_what_is_recorded(self):
        """Another installation with a session of the same id is owed nothing of a guarded send, whatever machine
        name either holds: the recipient names this installation's instance id. A plain send names none."""
        sid, _ = self.opened(name="beta", inbox=True)
        for argv in (("send", "--session", sid, sid, "bound"), ("say", "--to", "@" + sid, "plain")):
            code, out = self.cli(*argv)
            self.assertEqual(code, 0, out)
        sminos.forget_caches()
        bound, plain = [e for p in sminos.known_projects() for e in sminos.log_read(p)
                        if e["kind"] in ("say", "human")]
        instance = sminos.daemon_module().instance_id()
        self.assertEqual(bound["to"], [{"session": sid, "alias": "beta", "instance": instance}])
        self.assertEqual(plain["to"], [{"session": sid, "alias": "beta"}])
        self.assertTrue(sminos.addressed_to(bound, sid))
        with mock.patch.object(sminos, "instance_id", lambda: str(uuidlib.uuid4())):
            self.assertFalse(sminos.addressed_to(bound, sid), "on another installation: owed nothing")
            self.assertTrue(sminos.addressed_to(plain, sid))
            self.assertEqual(sminos._addressees([bound, plain]), {sid: [plain]})
        with mock.patch.object(sminos, "host_name", lambda: "renamed"), \
                mock.patch.object(sminos, "is_self", lambda name, session="", fresh=False: name == "renamed"):
            self.assertTrue(sminos.addressed_to(bound, sid), "this installation under a new name: still owed")
        with mock.patch.object(sminos, "is_self", lambda name, session="", fresh=False: True):
            with mock.patch.object(sminos, "instance_id", lambda: str(uuidlib.uuid4())):
                self.assertFalse(sminos.addressed_to(bound, sid),
                                 "another installation given this machine's former name: owed nothing")

    def test_an_empty_session_is_refused(self):
        sid, _ = self.opened(name="beta", inbox=True)
        code, out = self.cli("send", "--session", "", sid, "x")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.messages(), [])
        self.assertEqual(self.inbox(sid), [])

    def test_a_member_of_another_project_found_by_a_short_name_is_refused(self):
        """From this project, a guarded send to a short id this project does not hold is not taken from another
        project: refused, nothing in that project's log. Its whole id still names it."""
        other = self.repo("other")
        q = self.project_of(other)
        sid, proc = self.session(root=other, name="far")
        sock = os.path.join(self.home, "in-%s.sock" % sid[:8])
        self.inboxes[sid] = sock + ".received"
        open(self.inboxes[sid], "a").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, self.inboxes[sid]])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, nameSource="user", messagingSocketPath=sock)
        self.reconcile(q)
        code, out = self.cli("send", "--session", sid, sid[:8], "across", cwd=self.root)
        self.assertEqual(code, 4, out)
        self.assertEqual(self.messages(), [], "nothing in either project's log")
        self.assertEqual(self.inbox(sid), [])
        code, out = self.cli("send", "--session", sid, sid, "by its id", cwd=self.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_a_seat_of_another_project_found_by_a_short_name_is_refused(self):
        """A seated session of another project, reached from this one by its short id (find_target's org-wide
        fallback): refused, nothing recorded. Its whole id still names it."""
        other = self.repo("other")
        q = self.project_of(other)
        sid, proc = self.session(root=other, name="far")
        sock = os.path.join(self.home, "in-%s.sock" % sid[:8])
        self.inboxes[sid] = sock + ".received"
        open(self.inboxes[sid], "a").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, self.inboxes[sid]])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, nameSource="user", messagingSocketPath=sock)
        self.seed_seat("g", "far", sid, other)
        self.reconcile(q)
        seat = next(x for x in sminos.seats() if x["alias"] == "far")
        self.assertEqual(sminos.seat_project(seat).id, q.id, "the seat is the other project's")
        code, out = self.cli("send", "--session", sid, sid[:8], "across", cwd=self.root)
        self.assertEqual(code, 4, out)
        self.assertEqual(self.messages(), [], "nothing in either project's log")
        self.assertEqual(self.inbox(sid), [])
        code, out = self.cli("send", "--session", sid, sid, "by its id", cwd=self.root)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.inbox(sid)), 1)

    def elsewhere(self, name="far", seat=False):
        """A live session of another project, with an inbox, seated there when `seat`: (its id, that project)."""
        other = self.repo("other")
        q = self.project_of(other)
        sid, proc = self.session(root=other, name=name)
        sock = os.path.join(self.home, "in-%s.sock" % sid[:8])
        self.inboxes[sid] = sock + ".received"
        open(self.inboxes[sid], "a").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, self.inboxes[sid]])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, nameSource="user", messagingSocketPath=sock)
        if seat:
            self.seed_seat("g", name, sid, other)
        self.reconcile(q)
        return sid, q

    def test_a_name_that_only_looks_qualified_or_whole_reaches_no_other_project(self):
        """Reach across projects follows how the target matched: an empty qualifier is none, and an alias shaped
        like an id is not the session's id. Refused, nothing recorded; the qualified name and the whole id reach."""
        for seated in (False, True):
            with self.subTest(seated=seated):
                if seated:
                    self.fresh()
                alias = str(uuidlib.uuid4())
                sid, q = self.elsewhere(name=alias, seat=seated)
                for target in ("/" + sid[:8], alias):
                    with self.subTest(target="the empty qualifier" if target.startswith("/") else "an id-shaped alias"):
                        code, out = self.cli("send", "--session", sid, target, "across", cwd=self.root)
                        self.assertEqual(code, 4, "%s: %s" % (target, out))
                self.assertEqual(self.messages(), [], "nothing in either project's log")
                self.assertEqual(self.inbox(sid), [])
                for target in ("%s/%s" % ("g" if seated else q.name, alias), sid):
                    code, out = self.cli("send", "--session", sid, target, "reached", cwd=self.root)
                    self.assertEqual(code, 0, "%s: %s" % (target, out))

    def test_a_push_written_whose_close_out_failed_still_says_its_id(self):
        """A projectless seat's direct push that wrote the frame and failed after: uncertain, exit 1, and the id
        the written frame carries said. One that failed before writing says none."""
        sid, seat_id = self.seated()
        real = sminos.seat_project
        with mock.patch.object(sminos, "seat_project", lambda seat, fresh=False:
                               None if seat and seat.get("seat_id") == seat_id else real(seat, fresh)):
            for phase, code_ in (("after", 1), ("before", None)):
                def failed(path, text, sender="", phase=phase):
                    raise sminos.SendFailed(phase, OSError("injected"))
                with self.subTest(phase=phase), mock.patch.object(sminos, "send_frame", failed):
                    code, out = self.cli("send", "--session", sid, sid, "x")
                    if phase == "after":
                        self.assertEqual(code, code_, out)
                        self.assertIn("UNCERTAIN", out)
                        self.assertRegex(out, ID_LINE)
                    else:
                        self.assertNotRegex(out, ID_LINE)

    def test_usage(self):
        sid, _ = self.seated()
        for argv in (("send", "--session", "nope", sid, "x"), ("send", "--session", sid, sid, "x", "--wait"),
                     ("send", "--session", sid, "codex:abc", "x")):
            with self.subTest(argv=argv):
                code, out = self.cli(*argv)
                self.assertEqual(code, 2, out)
        self.assertEqual(self.inbox(sid), [])

    def test_a_plain_send_without_session_is_refused(self):
        sid, _ = self.opened(name="beta", inbox=True)
        code, out = self.cli("send", "beta", "hi")
        self.assertEqual(code, 2, out)
        self.assertIn("say --to", out)
        self.assertEqual(self.inbox(sid), [])


if __name__ == "__main__":
    unittest.main()
