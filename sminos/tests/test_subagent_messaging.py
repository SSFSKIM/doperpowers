#!/usr/bin/env python3
"""Tests for Phase 2 C2/C3/C9: cross-session subagent addressing, crash-safe peer-tell,
session-bound channel routing, SendDelivery isolation, --broadcast-in channel/project resolution,
sminos_members self-owed parity, and mod-aware guide_text."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))

import http.server
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "skills", "sminos", "scripts"))
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)

import sminos  # noqa: E402
import sminos_bridge as bridge  # noqa: E402
import sminos_channels as channels  # noqa: E402
import sminos_control as control  # noqa: E402
import sminos_members as members_mod  # noqa: E402
import test_words_reply as twr  # noqa: E402
from seat_fixture import seed_seat  # noqa: E402


class FakeInbox:
    """Unix-socket inbox server capturing raw frames delivered to a session."""

    def __init__(self, path):
        self.path = path
        self.frames = []
        self._stop = False
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if os.path.exists(path):
            os.unlink(path)
        self._sock.bind(path)
        self._sock.listen(16)
        self._sock.settimeout(0.1)
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            data = b""
            with conn:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            if data:
                for line in data.decode("utf-8", errors="replace").splitlines():
                    if line.strip():
                        self.frames.append(json.loads(line))

    def close(self):
        self._stop = True
        try:
            self._sock.close()
        except OSError:
            pass
        self._t.join(timeout=2)


class FakeBridge:
    """Unix-socket HTTP server standing in for sminos_bridge.py /command endpoint."""

    def __init__(self, path, responder):
        self.path = path
        self.responder = responder
        self.received = []
        self._stop = False
        if os.path.exists(path):
            os.unlink(path)
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(path)
        self._sock.listen(16)
        self._sock.settimeout(0.1)
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                raw = b""
                conn.settimeout(1.0)
                while b"\r\n\r\n" not in raw:
                    c = conn.recv(65536)
                    if not c:
                        break
                    raw += c
                head, _, body = raw.partition(b"\r\n\r\n")
                cl = 0
                for ln in head.decode("latin1").splitlines():
                    if ln.lower().startswith("content-length:"):
                        cl = int(ln.split(":", 1)[1].strip())
                while len(body) < cl:
                    c = conn.recv(65536)
                    if not c:
                        break
                    body += c
                req = json.loads(body.decode("utf-8")) if body else {}
                self.received.append(req)
                status, payload = self.responder(req)
                resp_body = json.dumps(payload).encode("utf-8")
                resp = (
                    f"HTTP/1.1 {status} OK\r\n"
                    f"Content-Type: application/json\r\n"
                    f"Content-Length: {len(resp_body)}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("latin1") + resp_body
                conn.sendall(resp)

    def close(self):
        self._stop = True
        try:
            self._sock.close()
        except OSError:
            pass
        self._t.join(timeout=2)


class SubagentMessagingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sm.", dir="/tmp")
        self.home = os.path.join(self.tmp, "home")
        self.cfg = os.path.join(self.home, ".claude")
        self.smh = os.path.join(self.tmp, "sminos")
        self.repo = os.path.join(self.tmp, "repo")
        self.repo2 = os.path.join(self.tmp, "repo2")
        os.makedirs(os.path.join(self.cfg, "sessions"), exist_ok=True)
        os.makedirs(self.smh, mode=0o700, exist_ok=True)
        os.makedirs(self.repo, exist_ok=True)
        os.makedirs(self.repo2, exist_ok=True)
        self._old_env = dict(os.environ)
        os.environ.update(
            HOME=self.home,
            CLAUDE_CONFIG_DIR=self.cfg,
            SMINOS_HOME=self.smh,
            SMINOS_HOST="testhost",
            SMINOS_CLAUDE_BIN="/usr/bin/false",
            SMINOS_TASK=os.path.join(HERE, "task_standin.py"),
        )
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        sminos.forget_caches()
        subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", self.repo2], check=True)
        self.proj = sminos.make_project("proj-alpha", "alpha", "", self.repo)
        self.proj2 = sminos.make_project("proj-beta", "beta", "", self.repo2)
        for p in (self.proj, self.proj2):
            os.makedirs(os.path.join(sminos.projects_root(), p.id, "log"), exist_ok=True)
            sminos.write_json(os.path.join(sminos.projects_root(), p.id, "project.json"), {
                "project": p.id, "name": p.name, "remote": "", "root": p.root,
            })
        with open(os.path.join(self.repo, ".smns"), "w") as f:
            json.dump({"project": self.proj.id, "name": self.proj.name}, f)
        with open(os.path.join(self.repo2, ".smns"), "w") as f:
            json.dump({"project": self.proj2.id, "name": self.proj2.name}, f)
        self._inboxes = []
        self._bridges = []
        self._procs = []

    def tearDown(self):
        for b in self._bridges:
            b.close()
        for ib in self._inboxes:
            ib.close()
        for pr in self._procs:
            pr.terminate()
            pr.wait(timeout=3)
        os.environ.clear()
        os.environ.update(self._old_env)
        sminos.forget_caches()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_live_session(self, proj, sid, alias, kind="interactive", joined=True):
        holder = subprocess.Popen(["sleep", "300"])
        self._procs.append(holder)
        sock = os.path.join(self.tmp, f"inbox-{sid[:8]}.sock")
        ib = FakeInbox(sock)
        self._inboxes.append(ib)
        rec = {
            "pid": holder.pid,
            "sessionId": sid,
            "cwd": proj.root,
            "kind": kind,
            "name": alias,
            "nameSource": "user",
            "status": "idle",
            "messagingSocketPath": "uds:" + sock,
        }
        with open(os.path.join(self.cfg, "sessions", f"{holder.pid}.json"), "w") as f:
            json.dump(rec, f)
        if joined:
            fields = sminos.joined_fields(alias, kind, proj.root, "", "", "", "", "user", session=sid)
            sminos.lifecycle(proj, sid, "joined", **fields)
        sminos.forget_caches()
        return ib

    def add_bridge(self, sid, responder):
        sock = bridge.endpoint(sid)
        os.makedirs(os.path.dirname(sock), exist_ok=True)
        fb = FakeBridge(sock, responder)
        self._bridges.append(fb)
        return fb

    def run_cli(self, *args, sid=None, cwd=None):
        old_cwd = os.getcwd()
        if sid is not None:
            os.environ["CLAUDE_CODE_SESSION_ID"] = sid
        else:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        sminos.forget_caches()
        out, err = io.StringIO(), io.StringIO()
        code = 0
        try:
            os.chdir(cwd or self.repo)
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    a = sminos.build_parser().parse_args(list(args))
                    a.fn(a)
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else 1
        finally:
            os.chdir(old_cwd)
        return code, out.getvalue(), err.getvalue()

    def test_from_agent_reply_line_matches_maws_contract_and_routes_back_via_peer_tell(self):
        s_alice = "11111111-1111-4111-8111-111111111111"
        s_bob = "22222222-2222-4222-8222-222222222222"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        ib_bob = self.add_live_session(self.proj, s_bob, "bob")

        # 1. Subagent a1 of alice sends to @bob with --from-agent a1
        rc, out, err = self.run_cli("say", "--to", "@bob", "--from-agent", "a1_sub", "--require-session",
                                    "hello from subagent", sid=s_alice)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(ib_bob.frames), 1)
        content = ib_bob.frames[0]["message"]["content"]
        body = twr.unwrapped(content)
        # Single-line MAWS SMINOS_REPLY_LINE matches `@proj-alpha/<uuid>.a1_sub`!
        self.assertIsNotNone(twr.SMINOS_REPLY_LINE.search(body), body)
        self.assertIn(f"@{self.proj.id}/{s_alice}.a1_sub", body)
        # Verify sminos_parts() still parses body cleanly
        frame, words, note = twr.sminos_parts(body)
        self.assertIsNotNone(frame)
        self.assertEqual(words.strip(), "hello from subagent")
        self.assertIsNone(note)

        # 2. Bob replies to alice's subagent address; alice has a live bridge answering peer-tell
        fb = self.add_bridge(s_alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        addr = f"@{self.proj.id}/{s_alice}.a1_sub"
        rc, out, err = self.run_cli("say", "--to", addr, "--require-session", "reply to subagent", sid=s_bob)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("delivered into subagent a1_sub", out)
        self.assertEqual(len(fb.received), 1)
        self.assertEqual(fb.received[0]["op"], "peer-tell")
        self.assertEqual(fb.received[0]["agentId"], "a1_sub")
        self.assertEqual(fb.received[0]["session"], s_alice)
        self.assertTrue(fb.received[0].get("key", "").startswith(f"{self.proj.id}:"))
        # Fallback label stripped from subagent delivery, closed with MessageAgent reply hint
        self.assertNotIn("this message is for your subagent", fb.received[0]["text"])
        self.assertIn("reply to subagent", fb.received[0]["text"])
        self.assertIn(f'[To reply, use MessageAgent with to: "@{self.proj.id}/{s_bob[:8]}"]', fb.received[0]["text"])
        # Main inbox received nothing
        self.assertEqual(len(ib_alice.frames), 0)

    def test_subagent_addresses_do_not_follow_a_continuation(self):
        former = "11111111-1111-4111-8111-111111111111"
        successor = "22222222-2222-4222-8222-222222222222"
        sender = "33333333-3333-4333-8333-333333333333"
        sminos.lifecycle(self.proj, former, "joined", **sminos.joined_fields(
            "alice", "interactive", self.repo, "", "", "", "", "user", session=former))
        sminos.lifecycle(self.proj, former, "retired", reason="continued", to=successor)
        inbox = self.add_live_session(self.proj, successor, "alice")
        self.add_live_session(self.proj, sender, "bob")
        fb = self.add_bridge(successor, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        member = sminos.member_row(self.proj, successor)
        self.assertIn(former, member.former)
        rc, out, err = self.run_cli("say", "--to", f"@{self.proj.id}/{former}.a1", "--require-session",
                                    "only for the old session", sid=sender)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
        self.assertFalse(sminos.log_read(self.proj, kinds=("say",)))
        self.assertEqual(fb.received, [])
        self.assertEqual(inbox.frames, [])

        # The same stale address cannot enter via a channel or be replayed from an old channel log.
        thread = member.thread or former
        with mock.patch.object(channels, "_refuse_uncarried"), \
                mock.patch.object(channels, "roster", return_value=[(self.proj, member)]), \
                mock.patch.object(channels, "thread_of_row", return_value=(thread, successor)), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as refused:
            channels.agent_entry(self.proj, former)
        self.assertEqual(refused.exception.code, sminos.EXIT_UNKNOWN)
        owing = channels.Owing(self.proj, thread, successor, {}, self.proj, member, None)
        event = {"writer": sminos.writer_id(sender), "seq": 1,
                 "to": [{"thread": thread, "session": former, "agent": "a1"}]}
        self.assertTrue(channels.agent_stale(owing, event))

    def test_channel_verdicts_settle_stale_agent_without_pushing_to_replacement(self):
        former = "11111111-1111-4111-8111-111111111111"
        successor = "22222222-2222-4222-8222-222222222222"
        sender = "33333333-3333-4333-8333-333333333333"
        inbox = self.add_live_session(self.proj, successor, "alice")
        fb = self.add_bridge(successor, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        member = sminos.member_row(self.proj, successor)
        owing = channels.Owing(self.proj2, former, successor, {}, self.proj, member, None)
        for deliver, verdict in ((sminos.deliver_reach, "deliver"), (sminos.deliver_verdict, "peer")):
            with self.subTest(verdict=verdict), mock.patch.object(channels, "still_owed", return_value=True):
                event = sminos.log_append(self.proj2, sminos.writer_id(sender), "say", thread=sender,
                                          to=[{"thread": former, "session": former, "agent": "a1"}], text="private")
                self.assertEqual(deliver(self.proj2, member, event, verdict, owing=owing), "recorded")
                self.assertTrue(sminos.settled_already(self.proj2, former, event["writer"], event["seq"]))
        self.assertEqual(fb.received, [])
        self.assertEqual(inbox.frames, [])

    def test_routes_never_infer_an_agent_from_a_thread_alone(self):
        former = "11111111-1111-4111-8111-111111111111"
        successor = "22222222-2222-4222-8222-222222222222"
        event = {"kind": "say", "writer": sminos.writer_id(former), "seq": 1,
                 "to": [{"thread": former, "session": former, "agent": "a1"}]}
        with mock.patch.object(control, "deliver_agent", return_value=True) as tell, \
                mock.patch.object(sminos, "send_frame"):
            control._routes({}, successor, "test", event, self.proj, False, None, thread=former)
        tell.assert_not_called()

    def test_definite_refusal_falls_back_to_main_and_ambiguous_never_double_delivers(self):
        s_alice = "11111111-1111-4111-8111-111111111112"
        s_bob = "22222222-2222-4222-8222-222222222223"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")

        # 1. Definite refusal (code: "refused" e.g. user-stopped subagent) -> falls back to main, labelled!
        fb = self.add_bridge(s_alice, lambda req: (200, {"ok": False, "code": "refused", "error": "stopped by user"}))
        addr = f"@{self.proj.id}/{s_alice}.a_stopped"
        rc, out, err = self.run_cli("say", "--to", addr, "--require-session", "check this", sid=s_bob)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("sent to its main loop, labelled for subagent a_stopped", out)
        self.assertEqual(len(ib_alice.frames), 1)
        self.assertIn("this message is for your subagent a_stopped", ib_alice.frames[0]["message"]["content"])
        # Pre-handoff fence was cleared on refusal and settled normally
        rec = sminos.delivered_load(self.proj, s_alice)
        w = sminos._delivery(rec, sminos.writer_id(s_bob))
        self.assertIsNone(w.get("pushed"))
        fb.close()
        self._bridges.remove(fb)

        # 2. Ambiguous answer (HTTP 504) -> settles sent?, NEVER falls back to main!
        self.add_bridge(s_alice, lambda req: (504, {"ok": False, "error": "timed out"}))
        rc, out, err = self.run_cli("say", "--to", f"@{self.proj.id}/{s_alice}.a_slow", "--require-session",
                                    "ambiguous delivery", sid=s_bob)
        self.assertEqual(rc, sminos.EXIT_PARTIAL, out + err)
        self.assertIn("not known", out)
        # Main inbox STILL has only the first message — no double delivery!
        self.assertEqual(len(ib_alice.frames), 1)

    def test_a_send_out_of_time_mid_delivery_says_what_is_recorded_and_what_never_will_be(self):
        """SayBound: the first subagent's bridge holds its answer past the time a send has. That message is recorded
        and said so; the second, not come to, is said to need sending again, and is never recorded."""
        s_alice = "11111111-1111-4111-8111-111111111114"
        s_bob = "22222222-2222-4222-8222-222222222225"
        self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")
        handed, gone = os.path.join(self.repo, "handed"), threading.Event()

        def slow(_req):
            open(handed, "w").close()
            gone.wait(30)
            return 200, {"ok": True, "result": {"sent": True}}
        self.add_bridge(s_alice, slow)
        # The process's own bound, brought forward once the bridge holds the message: no clock to race.
        code = ("import os, sys, threading, time; sys.path.insert(0, sys.argv[1]); import sminos\n"
                "def hurry():\n"
                "    while not os.path.exists(sys.argv[2]): time.sleep(0.05)\n"
                "    sminos.SAY_TO['bound'].by = 0\n"
                "threading.Thread(target=hurry, daemon=True).start()\n"
                "a = sminos.build_parser().parse_args(sys.argv[3:]); a.fn(a)\n")
        try:
            r = subprocess.run([sys.executable, "-B", "-c", code, SCRIPTS, handed, "say", "--json", "--require-session",
                                "--to", f"@{self.proj.id}/{s_alice}.a_one", "--to", f"@{self.proj.id}/{s_alice}.a_two",
                                "hello"], cwd=self.repo, capture_output=True, text=True, timeout=60,
                               env=dict(os.environ, CLAUDE_CODE_SESSION_ID=s_bob, SMINOS_SAY_BY=str(time.time() + 600)))
        finally:
            gone.set()
        self.assertEqual(r.returncode, sminos.EXIT_PARTIAL, (r.stdout, r.stderr))
        report = json.loads(r.stdout)
        one, two = report["recipients"]
        self.assertEqual((report["nothing_sent"], len(report["recorded"])), (False, 1))
        self.assertEqual((one["failed"], two["failed"], two["status"]), (True, True, None), report)
        self.assertIn("not known: recorded and handed to its session's bridge", one["status"])
        self.assertIn("send it again", two["reason"])
        sminos.forget_caches()
        self.assertEqual([e["to"][0]["agent"] for e in sminos.log_read(self.proj) if e["kind"] == "say"], ["a_one"])

    def test_a_subagent_message_a_moving_session_held_is_pending_when_the_send_runs_out_of_time(self):
        """Its session stands still for a move: the bridge took nothing, the fence is gone and a later pass sends it."""
        s_alice, s_bob = "11111111-1111-4111-8111-111111111115", "22222222-2222-4222-8222-222222222226"
        self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")
        self.add_bridge(s_alice, lambda _req: (200, {"ok": False, "code": "moving", "error": "it is being moved"}))
        ev = sminos.log_append(self.proj, sminos.writer_id(s_bob), "say", **{
            "from": "bob", "to": [{"session": s_alice, "alias": "alice", "agent": "a_one"}], "text": "hello"})
        bound = sminos.SayBound([], sminos._SayTrack(), time.time() + 600)
        with mock.patch.dict(sminos.SAY_TO, bound=bound), self.assertRaises(sminos.PushHeld):
            control.deliver_agent(s_alice, "a_one", "hello", self.proj, ev)
        bound.end()
        self.assertEqual(bound.fenced, set())
        sminos.delivered_handoff(self.proj, s_alice, sminos.position(ev), ev["seq"], "sent?")   # no fence stands in its way

    def test_crash_after_pre_handoff_fence_recovers_as_uncertain_without_resending(self):
        s_alice = "11111111-1111-4111-8111-111111111113"
        s_bob = "22222222-2222-4222-8222-222222222224"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")

        calls = []
        fb = self.add_bridge(s_alice, lambda req: (calls.append(req), (200, {"ok": True, "result": {"sent": True}}))[1])
        # Append an event for subagent a_crash directly and simulate a crash right after delivered_handoff
        w = sminos.writer_id(s_bob)
        ev = sminos.log_append(self.proj, w, "say", **{"from": "bob",
                                                        "to": [{"session": s_alice, "alias": "alice", "agent": "a_crash"}],
                                                        "text": f"{sminos.agent_label('a_crash')}\ncrash test"})
        sminos.delivered_handoff(self.proj, s_alice, w, ev["seq"], "sent?")
        member_alice = next(m for m in sminos.members(self.proj) if m.session == s_alice)
        res = sminos.deliver_next(self.proj, member_alice, due=True)
        # Recovered as sent? without calling peer-tell again OR falling back to main!
        self.assertEqual(calls, [])
        self.assertEqual(len(ib_alice.frames), 0)
        self.assertEqual(res["outcomes"], [(ev, "sent?")])

    def fenced_delivery(self):
        sid = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        inbox = self.add_live_session(self.proj, sid, "alice")
        member = sminos.member_row(self.proj, sid)
        event = sminos.log_append(self.proj, writer, "say", **{
            "from": "bob", "to": [{"session": sid, "alias": "alice", "agent": "a1"}],
            "text": f"{sminos.agent_label('a1')}\nnever replay"})
        sminos.delivered_handoff(self.proj, sid, writer, event["seq"])
        return member, event, inbox, os.path.join(self.proj.home, "delivered", sid + ".json")

    def test_unreadable_handoff_blocks_daemon_and_send_without_rewriting(self):
        member, event, inbox, path = self.fenced_delivery()
        sid, writer = member.session, event["writer"]
        fb = self.add_bridge(sid, lambda req: (200, {"ok": False, "code": "refused", "error": "stopped"}))
        before = sminos.json_at(path)
        read = sminos.json_at

        def fail_fence(name):
            if name == path:
                raise OSError("lost access")
            return read(name)

        for mode in ("daemon", "send"):
            with self.subTest(mode=mode), mock.patch.object(sminos, "json_at", side_effect=fail_fence):
                if mode == "daemon":
                    result = sminos.deliver_next(self.proj, member, due=True)
                    self.assertEqual(result["outcomes"], [])
                else:
                    delivery = sminos.SendDelivery(self.proj, sid, writer, event)
                    try:
                        if not delivery.held:
                            delivery.push(sminos.peer_for_session(sid), sid, live=True)
                        self.assertIn("cannot be read", delivery.held or "")
                        self.assertEqual(delivery.queue, [])
                    finally:
                        delivery.release()
                self.assertEqual(read(path), before)
                self.assertEqual(fb.received, [])
                self.assertEqual(inbox.frames, [])

    def test_endpoint_defers_transiently_unreadable_fence_with_or_without_bridge(self):
        member, event, inbox, path = self.fenced_delivery()
        read = sminos.json_at
        before = read(path)

        def read_once_bad(name):
            nonlocal failure
            if name == path and failure is not None:
                err, failure = failure, None
                raise err
            return read(name)

        fb = None
        for bridged in (False, True):
            if bridged:
                fb = self.add_bridge(member.session, lambda req: (200, {"ok": True, "result": {"sent": True}}))
            for deliver, word in ((sminos.deliver_verdict, "peer"), (sminos.deliver_reach, "deliver"),
                                  (sminos.words_unanswered, "timeout")):
                for failure in (OSError("lost access"), json.JSONDecodeError("torn", "{", 1)):
                    with self.subTest(bridge=bridged, deliver=deliver.__name__, failure=type(failure).__name__):
                        sminos.write_json(path, before)
                        with mock.patch.object(sminos, "json_at", side_effect=read_once_bad), \
                                mock.patch.object(sminos, "send_frame", wraps=sminos.send_frame) as send, \
                                mock.patch.object(sminos, "_conclude", wraps=sminos._conclude) as conclude:
                            result = deliver(self.proj, member, event, word)
                        self.assertIsNone(failure, "the delivery record was not read")
                        send.assert_not_called()
                        conclude.assert_not_called()
                        self.assertIsNone(result)
                        self.assertEqual(read(path), before)
                        self.assertEqual(inbox.frames, [])
                        if fb:
                            self.assertEqual(fb.received, [])

    def test_unanswered_does_not_count_a_timeout_against_a_handoff(self):
        member, event, _, path = self.fenced_delivery()
        sid, writer = member.session, event["writer"]
        for outcome in ("sent?", "sent"):
            with self.subTest(outcome=outcome):
                if outcome == "sent":
                    sminos.delivered_pushed(self.proj, sid, writer, event["seq"], outcome)
                with mock.patch.object(sminos, "_conclude", wraps=sminos._conclude) as conclude:
                    result = sminos.words_unanswered(self.proj, member, event, "timeout")
                conclude.assert_not_called()
                self.assertIsNone(result)
                self.assertEqual(sminos.json_at(path)[writer]["pushed"], [event["seq"], outcome])

    def test_late_fence_defers_delivery_instead_of_counting_a_failure(self):
        member, event, inbox, path = self.fenced_delivery()
        fb = self.add_bridge(member.session, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        read = sminos.json_at
        before = read(path)

        def stale_first_read(name):
            nonlocal first
            if first and name == path:
                first = False
                return {}
            return read(name)

        for deliver, arg in ((sminos.deliver_next, ()), (sminos.deliver_verdict, (event, "peer")),
                             (sminos.deliver_reach, (event, "deliver"))):
            with self.subTest(deliver=deliver.__name__):
                sminos.write_json(path, before)
                first = True
                with mock.patch.object(sminos, "json_at", side_effect=stale_first_read), \
                        mock.patch.object(sminos, "delivered_fail", wraps=sminos.delivered_fail) as fail:
                    result = deliver(self.proj, member, *arg)
                fail.assert_not_called()
                if deliver is sminos.deliver_next:
                    self.assertEqual(result["pending"], 1)
                    self.assertEqual(result["outcomes"], [])
                else:
                    self.assertIsNone(result)
                self.assertEqual(read(path), before)
                self.assertEqual(fb.received, [])
                self.assertEqual(inbox.frames, [])

    def test_refusal_cannot_fall_back_when_the_fence_is_unreadable(self):
        sid = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        fb = self.add_bridge(sid, lambda req: (200, {"ok": False, "code": "refused", "error": "stopped"}))
        path = os.path.join(self.proj.home, "delivered", sid + ".json")
        read = sminos.json_at

        def unreadable_after_post(name):
            if name == path and fb.received:
                raise OSError("lost access")
            return read(name)

        with mock.patch.object(sminos, "json_at", side_effect=unreadable_after_post):
            with self.assertRaises(sminos.DeliveryUnreadable):
                control.deliver_agent(sid, "a1", "no fallback", self.proj, {"writer": writer, "seq": 1})
        self.assertEqual(read(path)[writer]["pushed"], [1, "sent?"])

    def test_handoff_refuses_existing_or_unreadable_fence(self):
        sid = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        for outcome in ("sent?", "sent"):
            sminos.delivered_handoff(self.proj, sid, writer, 1, outcome)
            for attempt in (sminos.delivered_handoff, sminos.delivered_fail):
                with self.subTest(outcome=outcome, attempt=attempt.__name__):
                    with self.assertRaises(sminos.DeliveryFenced):
                        attempt(self.proj, sid, writer, 1)
                    self.assertEqual(sminos.delivered_load(self.proj, sid)[writer]["pushed"], [1, outcome])
        path = os.path.join(self.proj.home, "delivered", sid + ".json")
        for contents in ("{", "[]"):
            with open(path, "w") as f:
                f.write(contents)
            with self.subTest(contents=contents), self.assertRaises(sminos.PositionsUnread):
                sminos.delivered_handoff(self.proj, sid, writer, 1)
        os.unlink(path)
        os.symlink("missing", path)
        with self.assertRaises(sminos.PositionsUnread):
            sminos.delivered_handoff(self.proj, sid, writer, 1)
        self.assertTrue(os.path.islink(path))

    def test_send_delivery_settles_persisted_agent_handoff_before_next_send(self):
        alice = "11111111-1111-4111-8111-111111111111"
        bob = "22222222-2222-4222-8222-222222222222"
        inbox = self.add_live_session(self.proj, alice, "alice")
        fb = self.add_bridge(alice, lambda req: (200, {"ok": False, "code": "refused", "error": "stopped"}))
        writer = sminos.writer_id(bob)
        for outcome in ("sent?", "sent"):
            with self.subTest(outcome=outcome):
                if outcome == "sent":
                    # An older send skipped this broadcast on wake before
                    # fencing the next run, then died before settling either.
                    sminos.log_append(self.proj, writer, "say", **{
                        "from": "bob", "to": [{"session": alice, "alias": "alice"}],
                        "text": "never replay", "wake": True})
                old = sminos.log_append(self.proj, writer, "say", **{
                    "from": "bob", "to": [{"session": alice, "alias": "alice", "agent": "a_crash"}],
                    "text": f"{sminos.agent_label('a_crash')}\nnever replay"})
                sminos.delivered_handoff(self.proj, alice, writer, old["seq"], outcome)
                new = sminos.log_append(self.proj, writer, "say", **{
                    "from": "bob", "to": [{"session": alice, "alias": "alice"}], "text": "next send"})
                delivery = sminos.SendDelivery(self.proj, alice, writer, new)
                try:
                    delivery.push(sminos.peer_for_session(alice), alice, live=True)
                    delivery.settle()
                finally:
                    delivery.release()
                self.assertEqual(fb.received, [])
                self.assertEqual(len(inbox.frames), 1)
                body = inbox.frames.pop()["message"]["content"]
                self.assertIn("next send", body)
                self.assertNotIn("never replay", body)
                record = sminos.delivered_load(self.proj, alice)[writer]
                self.assertEqual(record["settled"], new["seq"])
                self.assertNotIn("pushed", record)

    def test_woken_send_settles_skipped_broadcast_before_fencing_agent(self):
        alice = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        inbox = self.add_live_session(self.proj, alice, "alice")
        fb = self.add_bridge(alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        sminos.log_append(self.proj, writer, "say", **{
            "from": "bob", "to": [{"session": alice, "alias": "alice"}], "text": "live only", "wake": True})
        agent = sminos.log_append(self.proj, writer, "say", **{
            "from": "bob", "to": [{"session": alice, "alias": "alice", "agent": "a1"}],
            "text": f"{sminos.agent_label('a1')}\nhello"})
        delivery = sminos.SendDelivery(self.proj, alice, writer, agent)
        try:
            delivery.push(sminos.peer_for_session(alice), alice, live=False)
            delivery.settle()
        finally:
            delivery.release()
        self.assertEqual(len(fb.received), 1)
        self.assertEqual(inbox.frames, [])
        self.assertTrue(sminos.settled_already(self.proj, alice, writer, agent["seq"]))

    def test_peer_tell_requires_a_durable_handoff(self):
        alice = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        fb = self.add_bridge(alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        for project, seq in ((None, 1), (self.proj, None)):
            with self.subTest(project=project, seq=seq):
                with self.assertRaises(sminos.SendFailed) as failure:
                    control.deliver_agent(alice, "a1", "no fence", project, {"writer": writer, "seq": seq})
                self.assertEqual(failure.exception.phase, "before")
        self.assertEqual(fb.received, [])

    def test_failed_fence_sync_blocks_peer_tell(self):
        sid = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        fb = self.add_bridge(sid, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        for failure in ([OSError("file sync")], [None, OSError("directory sync")]):
            with self.subTest(failure=failure), mock.patch.object(os, "fsync", side_effect=failure):
                with self.assertRaises(sminos.SendFailed) as caught:
                    control.deliver_agent(sid, "a1", "must sync", self.proj, {"writer": writer, "seq": 1})
                self.assertEqual(caught.exception.phase, "before")
                self.assertEqual(fb.received, [])

    def test_discovery_never_reconciles_even_on_an_exact_seat_lookup(self):
        sid = "11111111-1111-4111-8111-111111111111"
        seat = seed_seat("team", "vacant", cwd=self.repo)
        self.add_live_session(self.proj, sid, "alice", joined=False)
        with sminos.no_reconcile():
            self.assertEqual(sminos.reconcile(self.proj), 0)
            self.assertEqual(sminos.find_target(seat)[0], "seat")
            self.assertEqual(sminos._reconcile(self.proj, [], sminos._local_sessions(self.proj, []), {}), [])
            self.assertEqual(sminos.log_read(self.proj), [])
        self.assertGreater(sminos.reconcile(self.proj), 0)
        self.assertEqual(sminos.latest_membership(sminos.log_read(self.proj)), "joined")

    def test_discovery_never_repairs_an_older_channel_join(self):
        sid = "11111111-1111-4111-8111-111111111111"
        self.add_live_session(self.proj, sid, "alice")
        ch = sminos.make_project("5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c", "ops-ch", "", "")
        sminos.log_append(ch, sminos.writer_id(sid), "joined", session=sid, machine=sminos.host_name())
        events = sminos.log_read(ch)
        with sminos.no_reconcile():
            self.assertEqual(sminos._reconcile_channel(ch, events, {}), [])
            self.assertEqual(sminos.log_read(ch), events)
        self.assertEqual([e["kind"] for e in sminos._reconcile_channel(ch, events, {})], ["retired"])

    def test_deliver_next_fences_with_the_log_even_when_registration_is_gone(self):
        alice = "11111111-1111-4111-8111-111111111111"
        writer = sminos.writer_id("22222222-2222-4222-8222-222222222222")
        self.add_live_session(self.proj, alice, "alice")
        member = next(m for m in sminos.members(self.proj) if m.session == alice)
        event = sminos.log_append(self.proj, writer, "say", **{
            "from": "bob", "to": [{"session": alice, "alias": "alice", "agent": "a1"}],
            "text": f"{sminos.agent_label('a1')}\nhello"})
        fences = []

        path = os.path.join(self.proj.home, "delivered", alice + ".json")

        def answer(req):
            fences.append((sminos.delivered_load(self.proj, alice).get(writer, {}).get("pushed"),
                           [c.kwargs.get("durable") for c in writes.call_args_list if c.args[0] == path]))
            return 200, {"ok": True, "result": {"sent": True}}

        fb = self.add_bridge(alice, answer)
        with mock.patch.object(sminos, "known_project", return_value=None), \
                mock.patch.object(sminos, "write_json", wraps=sminos.write_json) as writes:
            result = sminos.deliver_next(self.proj, member, due=True)
        self.assertEqual(result["outcomes"], [(event, "sent")])
        self.assertEqual(fences, [([event["seq"], "sent?"], [True])])
        self.assertTrue(fb.received[0].get("key"))

    def test_mixed_subagents_and_main_batch_creates_independent_events(self):
        s_alice = "11111111-1111-4111-8111-111111111114"
        s_bob = "22222222-2222-4222-8222-222222222225"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")
        fb = self.add_bridge(s_alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))

        rc, out, err = self.run_cli(
            "say",
            "--to", f"@{self.proj.id}/{s_alice}.subA",
            "--to", f"@{self.proj.id}/{s_alice}.subB",
            "--to", f"@{self.proj.id}/{s_alice}.subA",  # duplicate -> deduplicated!
            "--to", "@alice",
            "--require-session",
            "hello all three",
            sid=s_bob,
        )
        self.assertEqual(rc, 0, out + err)
        # Bridge received exactly 2 peer-tell calls (subA and subB, no duplicate subA)
        self.assertEqual([r["agentId"] for r in fb.received], ["subA", "subB"])
        # Main inbox received exactly 1 unlabelled message
        self.assertEqual(len(ib_alice.frames), 1)
        self.assertNotIn("this message is for your subagent", ib_alice.frames[0]["message"]["content"])
        self.assertIn("hello all three", ib_alice.frames[0]["message"]["content"])

    def test_mixed_failure_reports_distinguish_both_agents_and_main(self):
        alice = "11111111-1111-4111-8111-111111111114"
        bob = "22222222-2222-4222-8222-222222222225"
        self.add_live_session(self.proj, alice, "alice")
        self.add_live_session(self.proj, bob, "bob")
        for fault in ("deliver_next", "log_append", "say_into"):
            with self.subTest(fault=fault), mock.patch.object(sminos, fault, side_effect=OSError("busy")):
                rc, out, err = self.run_cli(
                    "say", "--to", f"@{alice}.a", "--to", f"@{alice}.b", "--to", "@alice",
                    "--require-session", "hello all three", sid=bob)
                self.assertNotEqual(rc, 0, out + err)
                # A subagent's line opens with the address it was given by (its session's id, not the alias).
                self.assertCountEqual(re.findall(r"^(?:@\S+ → )?(alice[^:]*):", out, re.M), ["alice.a", "alice.b", "alice"],
                                      out)
                self.assertIn("@%s.a → alice.a: " % alice, out)

    def test_say_to_json_reports_each_tag_in_input_order(self):
        # `say --to --json`, the contract MessageAgent reads (cmd_say_to's docstring): one object, an entry a tag as
        # typed, in input order; a second tag reaching one recipient names the first; a refused tag its words.
        alice = "11111111-1111-4111-8111-111111111116"
        bob = "22222222-2222-4222-8222-222222222227"
        carol = "33333333-3333-4333-8333-333333333338"
        self.add_live_session(self.proj, alice, "alice")
        self.add_live_session(self.proj, bob, "bob")
        self.add_live_session(self.proj, carol, "carol")
        self.add_bridge(alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))
        rc, out, err = self.run_cli("say", "--json", "--require-session", "--to", "@" + alice[:8], "--to", "@carol",
                                    "--to", "@alice", "--to", f"@{alice}.subA", "--to", "@nobody", "hello",
                                    sid=bob)
        self.assertEqual(rc, sminos.EXIT_PARTIAL, out + err)
        lines = out.splitlines()
        self.assertEqual(len(lines), 1, out)
        doc = json.loads(lines[0])
        self.assertEqual([r["to"] for r in doc["recipients"]], ["@" + alice[:8], "@carol", "@alice", f"@{alice}.subA",
                                                                 "@nobody"])
        short, c, again, sub, nobody = doc["recipients"]
        self.assertEqual((short["alias"], short["session"], short["project"]), ("alice", alice,
                                                                                 {"id": self.proj.id, "name": "alpha"}))
        self.assertFalse(short["failed"])
        self.assertTrue(short["status"])
        self.assertNotIn("same_as", short)
        self.assertEqual((c["alias"], c["session"], c["failed"]), ("carol", carol, False))
        self.assertEqual((again["same_as"], again["status"], again["session"]), ("@" + alice[:8], short["status"], alice))
        self.assertEqual((sub["alias"], sub["session"], sub["agent"]), ("alice", alice, "subA"))
        self.assertEqual(set(nobody), {"to", "status", "failed", "reason"})
        self.assertEqual((nobody["status"], nobody["failed"]), (None, True))
        self.assertIn("nobody", nobody["reason"])
        self.assertFalse(doc["nothing_sent"])
        self.assertTrue(doc["recorded"])
        self.assertTrue(all(set(r) == {"ref", "in"} for r in doc["recorded"]))
        self.assertNotIn("nothing was sent", out)

        # Nothing sent: the one object says so, with the refusal's exit; no bare line beside it.
        rc, out, err = self.run_cli("say", "--json", "--require-session", "--to", "@nobody", "hello", sid=bob)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
        doc = json.loads(out)
        self.assertTrue(doc["nothing_sent"])
        self.assertEqual(doc["recorded"], [])
        self.assertEqual([(r["to"], r["failed"]) for r in doc["recipients"]], [("@nobody", True)])

        # A refusal is kept whole: an alias that is a member elsewhere says the addresses that reach it.
        other = "44444444-4444-4444-8444-444444444449"
        self.add_live_session(self.proj2, other, "dora")
        rc, out, err = self.run_cli("say", "--json", "--require-session", "--to", "@dora", "hello", sid=bob)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
        [dora] = json.loads(out)["recipients"]
        first, *rest = dora["reason"].split("\n")
        self.assertTrue(first.startswith("no member @dora in ") and "elsewhere: " in first, dora["reason"])
        self.assertTrue(rest, "the refusal's continuation is kept: %r" % dora["reason"])
        self.assertIn(rest[-1], err)

        # --json reports a --to's recipients alone.
        rc, out, err = self.run_cli("say", "--json", "--broadcast", "hello", sid=bob)
        self.assertEqual(rc, sminos.EXIT_USAGE, out + err)

    def test_say_to_lines_open_with_the_tag_that_names_a_recipient_otherwise(self):
        alice = "11111111-1111-4111-8111-111111111117"
        bob = "22222222-2222-4222-8222-222222222228"
        self.add_live_session(self.proj, alice, "alice")
        self.add_live_session(self.proj, bob, "bob")
        rc, out, err = self.run_cli("say", "--require-session", "--to", "@" + alice[:8], "hi", sid=bob)
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"(?m)^@%s → alice: \S" % alice[:8])
        rc, out, err = self.run_cli("say", "--require-session", "--to", "@alice", "hi", sid=bob)
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"(?m)^alice: \S")

    def test_find_json_address_reaches_the_match_despite_a_short_alias_collision(self):
        alice = "11111111-1111-4111-8111-111111111114"
        bob = "22222222-2222-4222-8222-222222222225"
        self.add_live_session(self.proj, alice, "alice")
        self.add_live_session(self.proj, bob, alice[:8])
        answer = mock.Mock(text=json.dumps({"matches": [{"short": alice[:8], "why": "expert"}]}))
        with mock.patch.object(sminos.sibling_module("sminos_fork"), "ask_model", return_value=answer):
            rc, out, err = self.run_cli("find", "--json", "who is the expert?", sid=bob)
        self.assertEqual(rc, 0, out + err)
        [match] = json.loads(out)["matches"]

        def target(tag):
            return sminos.resolve_tag(self.proj, sminos.parse_to_tags([tag])[0])[1].session

        self.assertEqual(target("@" + alice[:8]), bob)
        self.assertEqual(target(match["address"]), alice)

    def test_channel_agent_address_routes_via_session_bound_project_log(self):
        s_alice = "11111111-1111-4111-8111-111111111115"
        s_bob = "22222222-2222-4222-8222-222222222226"
        self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj2, s_bob, "bob")
        fb = self.add_bridge(s_alice, lambda req: (200, {"ok": True, "result": {"sent": True}}))

        # Enroll machine and declare a channel holding alice (proj-alpha) and bob (proj-beta)
        os.makedirs(os.path.join(self.smh, "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(self.smh, "daemon", "identity.json"), {
            "org": "org-1", "name": "testhost", "hub": "http://127.0.0.1:9", "former": {},
        })
        cid = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"
        ch = sminos.make_project(cid, "ops-ch", "", "")
        os.makedirs(os.path.join(sminos.projects_root(), cid, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), cid, "project.json"), {
            "project": cid, "name": "ops-ch", "remote": "", "root": "", "kind": "channel",
        })
        # Mock channel roster resolution so agent_entry returns (entry, (self.proj, alice_member))
        alice_m = next(m for m in sminos.members(self.proj) if m.session == s_alice)
        rl10 = sminos.sibling_module("sminos_rl10")
        with mock.patch.object(channels, "agent_entry",
                               return_value=({"session": s_alice, "alias": "alice", "thread": s_alice}, (self.proj, alice_m))), \
                mock.patch.object(rl10, "cut_over", return_value=False):
            rc, out, err = self.run_cli("say", "--to", f"@ops-ch/{s_alice}.a_ch", "--require-session",
                                        "pinned via channel", sid=s_bob, cwd=self.repo2)
        self.assertEqual(rc, 0, out + err)
        # Written to proj-alpha's session-bound log, NOT ops-ch's thread-bound log!
        self.assertEqual(len(sminos.log_read(ch)), 0)
        proj_says = [e for e in sminos.log_read(self.proj) if e["kind"] == "say"]
        self.assertEqual(len(proj_says), 1)
        self.assertEqual(proj_says[0]["to"][0]["session"], s_alice)
        self.assertEqual(proj_says[0]["to"][0]["agent"], "a_ch")
        self.assertNotIn("thread", proj_says[0]["to"][0])
        self.assertEqual(len(fb.received), 1)

    def test_log_in_non_channel_refuses_cleanly_under_require_session(self):
        s_bob = "22222222-2222-4222-8222-222222222227"
        self.add_live_session(self.proj, s_bob, "bob")

        # 'alpha' is a PROJECT, not a declared channel -> --log --in alpha --require-session refuses cleanly!
        rc, out, err = self.run_cli("say", "--log", "--in", "alpha", "--require-session",
                                    "must refuse", sid=s_bob)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN)
        self.assertIn("nothing was sent", out)
        self.assertIn("no channel 'alpha'", err)

    def test_broadcast_in_routes_to_channel_or_project_and_refuses_unknown_or_conflict(self):
        s_alice = "11111111-1111-4111-8111-111111111117"
        s_bob = "22222222-2222-4222-8222-222222222228"
        s_carol = "33333333-3333-4333-8333-333333333339"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")
        ib_carol = self.add_live_session(self.proj2, s_carol, "carol")

        # Broadcast to another project via --broadcast-in
        rc, out, err = self.run_cli("say", "--broadcast", "--broadcast-in", "beta",
                                    "--require-session", "beta only", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(ib_carol.frames), 1)
        self.assertEqual(len(ib_alice.frames), 0)

        # Broadcast to a declared channel via --broadcast-in exercises the real channels.speak path end-to-end
        os.makedirs(os.path.join(self.smh, "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(self.smh, "daemon", "identity.json"), {
            "org": "org-1", "name": "testhost", "hub": "http://127.0.0.1:9", "former": {},
        })
        sminos.audience_module().keep_capabilities(["channels"])
        sminos.forget_caches()
        cid = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1d"
        ch = channels.register(cid, "ops")
        # Put alice and bob in channel ops via real `channel add` so real channels.speak delivers to alice (not bob)
        for target_sid in (s_alice, s_bob):
            rc_add, out_add, err_add = self.run_cli("channel", "add", "ops", target_sid[:8],
                                                    sid=target_sid, cwd=self.repo)
            self.assertEqual(rc_add, 0, out_add + err_add)
        sminos.forget_caches()
        rc, out, err = self.run_cli("say", "--broadcast", "--broadcast-in=ops",
                                    "--require-session", "ops only", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, 0, out + err)
        ch_events = [e for e in sminos.log_read(ch) if e.get("kind") == "say"]
        self.assertEqual(len(ch_events), 1, out + err)
        self.assertEqual(ch_events[0].get("text"), "ops only")
        self.assertEqual(len(ib_alice.frames), 1)
        self.assertEqual(len(ib_carol.frames), 1)  # carol not in ops (still only beta frame)

        # Pre-append audience refusal (StreamUnknown / Unreachable) under --require-session emits nothing was sent
        au = sminos.audience_module()
        for argv in (
            ("say", "--broadcast", "--broadcast-in=ops", "--require-session", "blocked"),
            ("say", "--log", "--in=ops", "--require-session", "blocked"),
        ):
            with mock.patch.object(sminos, "streams_for", side_effect=au.StreamUnknown("awaiting audience")):
                rc, out, err = self.run_cli(*argv, sid=s_bob, cwd=self.repo)
            self.assertEqual(rc, 1, out + err)
            self.assertEqual(out.strip().splitlines()[-1], "nothing was sent", out + err)

        # Unregistered channel-shaped UUID refuses cleanly with nothing was sent for both --broadcast-in and --log --in
        unreg_cid = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b99"
        for argv in (
            ("say", "--broadcast", "--broadcast-in=" + unreg_cid, "--require-session", "x"),
            ("say", "--log", "--in=" + unreg_cid, "--require-session", "x"),
        ):
            rc, out, err = self.run_cli(*argv, sid=s_bob, cwd=self.repo)
            self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
            self.assertEqual(out.strip().splitlines()[-1], "nothing was sent", out + err)

        # Ambiguous name shared by a channel and project refuses cleanly with nothing was sent for both modes
        cid_clash = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1e"
        os.makedirs(os.path.join(sminos.projects_root(), cid_clash, "log"), exist_ok=True)
        sminos.write_json(os.path.join(sminos.projects_root(), cid_clash, "project.json"), {
            "project": cid_clash, "name": "beta", "remote": "", "root": "", "kind": "channel",
        })
        sminos.forget_caches()
        for argv in (
            ("say", "--broadcast", "--broadcast-in=beta", "--require-session", "ambiguous"),
            ("say", "--log", "--in=beta", "--require-session", "ambiguous"),
        ):
            rc, out, err = self.run_cli(*argv, sid=s_bob, cwd=self.repo)
            self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
            self.assertEqual(out.strip().splitlines()[-1], "nothing was sent", out + err)

        # Retired project in org directory refuses in say_scope with nothing was sent under --require-session
        with mock.patch.object(sminos, "org_retired", side_effect=lambda pid: pid == self.proj2.id):
            rc, out, err = self.run_cli("say", "--broadcast", "--broadcast-in=" + self.proj2.id,
                                        "--require-session", "retired proj", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
        self.assertEqual(out.strip().splitlines()[-1], "nothing was sent", out + err)

        # Unknown target prints nothing was sent and exits non-zero
        rc, out, err = self.run_cli("say", "--broadcast", "--broadcast-in", "ghost",
                                    "--require-session", "nobody", sid=s_bob, cwd=self.repo)
        self.assertNotEqual(rc, 0)
        self.assertIn("nothing was sent", out)

        # Conflicting flags refused with EXIT_USAGE
        rc, out, err = self.run_cli("say", "--broadcast", "--broadcast-in", "beta", "--in", "ops",
                                    "--require-session", "conflict", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, sminos.EXIT_USAGE)
        rc, out, err = self.run_cli("say", "--log", "--broadcast-in", "beta",
                                    "--require-session", "wrong mode", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, sminos.EXIT_USAGE)

    def test_roster_tag_never_emits_broadcast_or_log_reserved_aliases(self):
        sid = "11111111-1111-4111-8111-111111111199"
        self.add_live_session(self.proj, sid, "org")
        m_base = next(m for m in sminos.members(self.proj) if m.session == sid)
        info = {}
        # Same project: bare reserved aliases (org, here) MUST qualify with project
        for alias in ("org", "here", "ORG", "Here"):
            tag = sminos._roster_tag(self.proj, m_base._replace(alias=alias), self.proj, info)
            self.assertNotEqual(tag.lower(), "@" + alias.lower())
            self.assertEqual(tag, "@%s/%s" % (sminos.tag_project(self.proj), alias))
        # Both same project and other project: all/log MUST include #short so they never broadcast or log
        for alias in ("all", "ALL", "log", "Log"):
            for here in (self.proj, self.proj2):
                tag = sminos._roster_tag(self.proj, m_base._replace(alias=alias), here, info)
                self.assertEqual(tag, "@%s/%s#%s" % (sminos.tag_project(self.proj), alias, m_base.short))
        # Multi-tier shared display name (e.g. hub + machine project) falls back to project ID for both reserved and ordinary qualified aliases
        with mock.patch.object(sminos, "project_tiers", return_value=[self.proj2, self.proj]):
            tag = sminos._roster_tag(self.proj, m_base._replace(alias="main"), self.proj, info)
            self.assertEqual(tag, "@%s/main" % self.proj.id)
            tag_ord = sminos._roster_tag(self.proj, m_base._replace(alias="worker"), self.proj2, info)
            self.assertEqual(tag_ord, "@%s/worker" % self.proj.id)
        # Display name with spaces falls back to project ID so reserved #short pins never require quoted#short
        spaced = self.proj._replace(name="My Team")
        with mock.patch.object(sminos, "tag_project", return_value="My Team"), \
                mock.patch.object(sminos, "project_tiers", return_value=[spaced]):
            tag = sminos._roster_tag(spaced, m_base._replace(alias="log"), spaced, info)
            self.assertEqual(tag, "@%s/log#%s" % (spaced.id, m_base.short))

    def test_broadcast_rejects_empty_selector_segments_before_writing(self):
        alice = "11111111-1111-4111-8111-111111111111"
        bob = "22222222-2222-4222-8222-222222222222"
        inbox = self.add_live_session(self.proj2, alice, "alice")
        self.add_live_session(self.proj, bob, "bob")
        for project, machine in ((",", "testhost"), ("alpha,", "testhost"), ("", "testhost"),
                                 ("beta", "testhost, "), ("beta", ""), ("beta", " ,testhost")):
            with self.subTest(project=project, machine=machine):
                rc, out, err = self.run_cli("say", "--broadcast", "--project", project,
                                            "--machine", machine, "hi", sid=bob)
                self.assertEqual(rc, sminos.EXIT_USAGE, out + err)
        self.assertEqual(inbox.frames, [])
        for project in (self.proj, self.proj2):
            self.assertFalse(any(e["kind"] == "say" for e in sminos.log_read(project)))

    def test_stop_thread_requires_caller_even_for_ordinary_targets(self):
        seed_seat("alpha", "child", "22222222-2222-4222-8222-222222222222", cwd=self.repo)
        with mock.patch.object(sminos, "_halt_pinned") as halt:
            for sid in (None, ""):
                with self.subTest(sid=sid):
                    rc, out, err = self.run_cli("stop-thread", "--mode", "halt", "--", "@child", sid=sid)
                    self.assertEqual(rc, sminos.EXIT_USAGE, out + err)
            halt.assert_not_called()

    def test_stop_thread_self_does_not_follow_a_replacement(self):
        caller = "11111111-1111-4111-8111-111111111111"
        successor = "22222222-2222-4222-8222-222222222222"
        seed_seat("alpha", "parent", caller, cwd=self.repo)
        seed_seat("alpha", "parent", successor, cwd=self.repo)
        with mock.patch.object(sminos, "_halt_pinned") as halt, mock.patch.object(sminos, "_retire_one") as retire, \
                mock.patch.object(sminos, "board_after_end"):
            for mode in ("halt", "retire"):
                with self.subTest(mode=mode):
                    rc, out, err = self.run_cli("stop-thread", "--mode", mode, "--", "self", sid=caller)
                    self.assertNotEqual(rc, 0, out + err)
            halt.assert_not_called()
            retire.assert_not_called()

    def test_subagent_cannot_stop_parent_thread_after_replacement(self):
        caller = "11111111-1111-4111-8111-111111111111"
        seed_seat("alpha", "parent", "33333333-3333-4333-8333-333333333333", cwd=self.repo)
        seed_seat("alpha", "parent", caller, cwd=self.repo)
        seed_seat("alpha", "parent", "22222222-2222-4222-8222-222222222222", cwd=self.repo)
        with mock.patch.object(sminos, "_halt_pinned") as halt, mock.patch.object(sminos, "_retire_one") as retire, \
                mock.patch.object(sminos, "board_after_end"):
            for mode in ("halt", "retire"):
                with self.subTest(mode=mode):
                    rc, out, err = self.run_cli("stop-thread", "--mode", mode, "--from-agent", "a1",
                                                "--", "@parent", sid=caller)
                    self.assertEqual(rc, sminos.EXIT_USAGE, out + err)
                    self.assertIn("subagent", err)
            halt.assert_not_called()
            retire.assert_not_called()

    def test_retire_refuses_a_different_spawned_seat_claiming_the_same_session(self):
        sid = "22222222-2222-4222-8222-222222222222"
        original = seed_seat("alpha", "child", sid, cwd=self.repo)
        duplicate = seed_seat("alpha", "shadow", "33333333-3333-4333-8333-333333333333", cwd=self.repo)
        sminos.meta_set(duplicate, {"current": sid, "sessions": [sid]})
        self.assertEqual(sminos.threads_module().current_record(sid, fresh=True)["thread"], original)
        with mock.patch.object(sminos, "seat_owner_guard"), mock.patch.object(sminos, "end_and_stop") as end, \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as refused:
            sminos._retire_one(sminos.reload_seat(duplicate), False, sid, thread_id=original)
        self.assertEqual(refused.exception.code, sminos.EXIT_UNKNOWN)
        end.assert_not_called()

    def test_stop_thread_pins_canonical_thread_across_lock_acquisition(self):
        caller = "11111111-1111-4111-8111-111111111111"
        child = "22222222-2222-4222-8222-222222222222"
        tid = seed_seat("alpha", "child", child, cwd=self.repo)
        threads = sminos.threads_module()
        # A human-opened record takes priority over an older seat still claiming the same session.
        other = threads.ensure("33333333-3333-4333-8333-333333333333")
        path = threads._human_path(other["thread"])
        for mode, lock_name in (("retire", "lock_seat"), ("halt", "launch_hold")):
            lock = getattr(sminos, lock_name)

            def moved(*args, **kwargs):
                held = lock(*args, **kwargs)
                sminos.write_json(path, dict(other, current=child, sessions=[child]))
                return held

            with self.subTest(mode=mode), mock.patch.object(sminos, lock_name, side_effect=moved), \
                    mock.patch.object(sminos, "seat_owner_guard") as guard, \
                    mock.patch.object(sminos, "end_and_stop", return_value=None) as end, \
                    mock.patch.object(sminos, "process_holds", return_value=(False, True)) as holds:
                sminos.write_json(path, other)
                rc, out, err = self.run_cli("stop-thread", "--mode", mode, "--", "@child", sid=caller)
                if mode == "retire":
                    self.assertEqual(guard.call_args.kwargs["thread_id"], tid)
                self.assertEqual(threads.current_record(child, fresh=True)["thread"], other["thread"])
                self.assertEqual(rc, sminos.EXIT_UNKNOWN, out + err)
                end.assert_not_called()
                holds.assert_not_called()

    def test_send_delivery_does_not_swallow_queued_agent_or_from_agent_events(self):
        s_alice = "11111111-1111-4111-8111-111111111118"
        s_bob = "22222222-2222-4222-8222-222222222229"
        self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")

        w = sminos.writer_id(s_bob)
        e1 = sminos.log_append(self.proj, w, "say", **{"from": "bob",
                                                        "to": [{"session": s_alice, "alias": "alice", "agent": "a1"}],
                                                        "text": f"{sminos.agent_label('a1')}\nfor subagent"})
        e2 = sminos.log_append(self.proj, w, "say", **{"from": "bob",
                                                        "to": [{"session": s_alice, "alias": "alice"}],
                                                        "text": "for main 1"})
        e3 = sminos.log_append(self.proj, w, "say", **{"from": "bob", "from_agent": "sub_sender",
                                                        "to": [{"session": s_alice, "alias": "alice"}],
                                                        "text": "from subagent"})
        e4 = sminos.log_append(self.proj, w, "say", **{"from": "bob",
                                                        "to": [{"session": s_alice, "alias": "alice"}],
                                                        "text": "for main 2"})
        sd = sminos.SendDelivery(self.proj, s_alice, w, e4)
        sd.events = sminos.log_read(self.proj)
        sd.queue = [e1, e2, e3, e4]
        sd.cursor = {}
        runs = sd.runs(live=True)
        # e1 isolated (agent target), e2 alone, e3 isolated (from_agent), e4 alone -> 4 separate runs!
        sd.release()
        self.assertEqual([[e["seq"] for e in r[2]] for r in runs], [[e1["seq"]], [e2["seq"]], [e3["seq"]], [e4["seq"]]])

    def test_sminos_members_self_owed_parity_matches_owed(self):
        s_alice = "11111111-1111-4111-8111-111111111119"
        self.add_live_session(self.proj, s_alice, "alice")
        w = sminos.writer_id(s_alice)
        # 1. Plain self-addressed event -> NOT owed
        e_plain = sminos.log_append(self.proj, w, "say", **{"from": "alice",
                                                            "to": [{"session": s_alice, "alias": "alice"}],
                                                            "text": "plain self"})
        # 2. Subagent-addressed self event -> OWED
        e_sub = sminos.log_append(self.proj, w, "say", **{"from": "alice",
                                                          "to": [{"session": s_alice, "alias": "alice", "agent": "a_own"}],
                                                          "text": f"{sminos.agent_label('a_own')}\nown sub"})
        # 3. SPAWN_MARK self event -> OWED
        e_spawn = sminos.log_append(self.proj, w, "say", **{"from": "alice",
                                                            "to": [{"session": s_alice, "alias": "alice"}],
                                                            "text": "thread started",
                                                            sminos.SPAWN_MARK: "0123456789abcdef"})
        logs = members_mod.Logs()
        logs.sync(self.proj)
        rec = sminos.delivered_load(self.proj, s_alice)
        self.assertTrue(logs.addressed_past(self.proj.home, s_alice, rec))
        d = logs.delivery(self.proj.home)
        proj_owed = [e["seq"] for e in d.owed(s_alice, rec)]
        core_owed = [e["seq"] for e in sminos._owed(sminos.log_read(self.proj), s_alice, rec)]
        self.assertEqual(proj_owed, [e_sub["seq"], e_spawn["seq"]])
        self.assertEqual(proj_owed, core_owed)
        self.assertNotIn(e_plain["seq"], proj_owed)

    def test_guide_text_switches_on_tools_mark(self):
        s_alice = "11111111-1111-4111-8111-111111111120"
        self.add_live_session(self.proj, s_alice, "alice")
        os.makedirs(os.path.join(self.smh, "daemon"), exist_ok=True)
        sminos.write_json(os.path.join(self.smh, "daemon", "identity.json"), {
            "org": "org-1", "name": "testhost", "hub": "http://127.0.0.1:9", "former": {},
        })
        sminos.forget_caches()
        g_tools = sminos.guide_text(s_alice, self.repo, tools=True)
        g_cli = sminos.guide_text(s_alice, self.repo, tools=False)
        for name in ("MessageAgent", "SpawnThread", "AgentRegistry", "ListEnv", "SearchThreads", "StopThread"):
            self.assertIn(name, g_tools)
        self.assertIn("sminos say --to", g_cli)
        self.assertNotIn("SpawnThread", g_cli)


if __name__ == "__main__":
    unittest.main()
