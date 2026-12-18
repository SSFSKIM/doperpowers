#!/usr/bin/env python3
"""Tests for Phase 2 C2/C3/C9: cross-session subagent addressing, crash-safe peer-tell,
session-bound channel routing, SendDelivery isolation, non-widening broadcast scope,
strict --in-channel, sminos_members self-owed parity, and mod-aware guide_text."""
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
            SMINOS_THIN="0",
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

    def add_live_session(self, proj, sid, alias, kind="interactive"):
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
        sminos.lifecycle(proj, sid, "joined", **sminos.joined_fields(alias, kind, proj.root, "", "", "", "", "user", session=sid))
        sminos.forget_caches()
        return ib

    def add_bridge(self, sid, responder):
        sock = bridge.endpoint(sid)
        os.makedirs(os.path.dirname(sock), exist_ok=True)
        fb = FakeBridge(sock, responder)
        self._bridges.append(fb)
        return fb

    def run_cli(self, *args, sid="", cwd=None):
        old_cwd = os.getcwd()
        if sid:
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
        self.assertTrue(fb.received[0].get("key", "").startswith(f"{self.proj.id}:"))
        # Fallback label stripped from subagent delivery, closed with Message reply hint
        self.assertNotIn("this message is for your subagent", fb.received[0]["text"])
        self.assertIn("reply to subagent", fb.received[0]["text"])
        self.assertIn(f'[To reply, use Message with to: "@{self.proj.id}/{s_bob[:8]}"]', fb.received[0]["text"])
        # Main inbox received nothing
        self.assertEqual(len(ib_alice.frames), 0)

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

    def test_strict_in_channel_never_falls_back_to_project_name(self):
        s_alice = "11111111-1111-4111-8111-111111111116"
        s_bob = "22222222-2222-4222-8222-222222222227"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")

        # 'alpha' is a PROJECT, not a declared channel -> --in-channel alpha MUST refuse!
        rc, out, err = self.run_cli("say", "--to", "@alice", "--in-channel", "alpha", "--require-session",
                                    "must refuse", sid=s_bob)
        self.assertNotEqual(rc, 0)
        self.assertIn("nothing was sent", out)
        self.assertIn("no channel 'alpha'", err)
        self.assertEqual(len(ib_alice.frames), 0)

    def test_broadcast_this_project_machine_does_not_widen_to_other_projects(self):
        s_alice = "11111111-1111-4111-8111-111111111117"
        s_bob = "22222222-2222-4222-8222-222222222228"
        s_carol = "33333333-3333-4333-8333-333333333339"
        ib_alice = self.add_live_session(self.proj, s_alice, "alice")
        self.add_live_session(self.proj, s_bob, "bob")
        ib_carol = self.add_live_session(self.proj2, s_carol, "carol")

        rc, out, err = self.run_cli("say", "--broadcast", "--this-project", "--machine", "testhost",
                                    "--require-session", "alpha only", sid=s_bob, cwd=self.repo)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(ib_alice.frames), 1)
        self.assertEqual(len(ib_carol.frames), 0)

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
        for name in ("Message", "SpawnThread", "AgentRegistry", "ListEnv", "SearchSessions", "StopThread"):
            self.assertIn(name, g_tools)
        self.assertIn("sminos say --to", g_cli)
        self.assertNotIn("SpawnThread", g_cli)


if __name__ == "__main__":
    unittest.main()
