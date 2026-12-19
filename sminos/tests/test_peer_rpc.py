#!/usr/bin/env python3
"""Phase 3 Track B tests: peer-machine RL2 RPC, composite peer ledger isolation,
allow_peer_rpc policy, hub-only ListEnv staleness & readiness, RL10 peer-hello door
recovery (peer-query + atomic peer-tombstone), and isolated peer.spawn / peer.stop executors."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from unittest import mock

TESTS = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.realpath(os.path.join(TESTS, "..", "skills", "sminos", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import sminos  # noqa: E402
import sminos_agent_threads as sat  # noqa: E402
import sminos_peer as peer  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_rpc as rpc  # noqa: E402


class FakePeerDoorServer:
    """Real AF_UNIX server speaking mawsd's Phase 3 C4 RL10 `peer-hello` door protocol."""

    def __init__(self, sock_path, token, handler):
        self.sock_path = sock_path
        self.token = token
        self.handler = handler
        self.requests = []
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(sock_path)
        os.chmod(sock_path, 0o600)
        self._srv.listen(8)
        self._srv.settimeout(0.1)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        buf = b""
        welcomed = False
        conn.settimeout(2.0)
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line:
                        continue
                    frame = json.loads(line.decode("utf-8"))
                    if not welcomed:
                        if frame.get("t") != "peer-hello" or frame.get("token") != self.token:
                            return
                        welcomed = True
                        w = {"t": "peer-welcome", "protocol": {"major": 1, "minor": 0},
                             "ref": "ref_self_00000000000001", "name": "mac-a",
                             "hub_connected": True, "peers_supported": True}
                        conn.sendall((json.dumps(w) + "\n").encode("utf-8"))
                        continue
                    self.requests.append(frame)
                    reply = self.handler(frame)
                    if reply == "DROP":
                        return
                    if reply is not None:
                        conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def close(self):
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)


class PeerRpcBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sminos-peer-test-")
        self.home = os.path.join(self.tmp, "home")
        self.sminos_home = os.path.join(self.tmp, "sminos")
        self.gh = os.path.join(self.home, "Developer", "GitHub")
        os.makedirs(self.gh, exist_ok=True)
        os.makedirs(os.path.join(self.home, ".claude", "sessions"), exist_ok=True)
        os.makedirs(os.path.join(self.sminos_home, "daemon"), exist_ok=True)
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            json.dump({"permissions": {"defaultMode": "auto"}}, f)
        self._env = dict(os.environ)
        os.environ["HOME"] = self.home
        os.environ["SMINOS_HOME"] = self.sminos_home
        os.environ["SMINOS_CHECKOUTS_DIR"] = self.gh
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        os.environ.pop("SMINOS_RL10", None)
        sminos.forget_caches()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        sminos.forget_caches()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_identity(self, name="mac-a", org="org-1"):
        sminos.write_json(os.path.join(self.sminos_home, "daemon", "identity.json"), {
            "org": org, "hub": "https://hub.example", "name": name, "ref": "ref_" + name + "_0000000001",
            "former": {}, "enrolled": sminos.now(), "cutover": sminos.now(), "build": "test",
        })
        sminos.forget_caches()

    def write_rl10(self, sock_path, token=None):
        token = token or ("ab" * 32)
        rl10_path = os.path.join(self.tmp, "rl10.json")
        with open(rl10_path, "w") as f:
            json.dump({"socket": sock_path, "pid": os.getpid(), "build": "test", "token": token, "protocol": 1}, f)
        os.chmod(rl10_path, 0o600)
        os.environ["SMINOS_RL10"] = rl10_path
        return rl10_path, token


class PolicyAndCheckoutsTest(PeerRpcBase):
    def test_allow_peer_rpc_default_toggle_sync_and_fail_closed(self):
        p = policy.load()
        self.assertFalse(p["read_only"])
        self.assertTrue(p["allow_peer_rpc"])
        self.assertFalse(p["allow_peer_rpc_set"])
        self.assertEqual(policy.wire_policy(), {"read_only": False, "ceiling": "settings"})
        self.assertNotIn("peer-rpc:", policy.describe(p))

        # Toggle --peer-rpc off via cmd_policy
        policy.cmd_policy(types.SimpleNamespace(read_only=None, ceiling=None, peer_rpc="off"))
        p2 = policy.load()
        self.assertFalse(p2["allow_peer_rpc"])
        self.assertTrue(p2["allow_peer_rpc_set"])
        self.assertFalse(policy.allow_peer_rpc())
        self.assertEqual(policy.wire_policy(), {"read_only": False, "ceiling": "settings", "allow_peer_rpc": False})
        self.assertIn("peer-rpc: off", policy.describe(p2))

        # Round-trip endpoint policy & unsent_change
        policy.take_endpoint({"read_only": False, "ceiling": "settings", "allow_peer_rpc": False})
        self.assertEqual(policy.unsent_change(), {})
        policy.cmd_policy(types.SimpleNamespace(read_only=None, ceiling=None, peer_rpc="on"))
        self.assertEqual(policy.unsent_change(), {"allow_peer_rpc": True})
        self.assertTrue(policy.allow_peer_rpc())

        # Corrupt non-boolean allow_peer_rpc fails closed (read_only=True, allow_peer_rpc=False)
        policy.write({"read_only": False, "allow_peer_rpc": "yes"})
        p_bad = policy.load()
        self.assertTrue(p_bad["read_only"])
        self.assertFalse(p_bad["allow_peer_rpc"])
        self.assertFalse(policy.allow_peer_rpc())

    def test_peer_checkouts_allows_github_children_and_blocks_escaping_symlinks(self):
        repo = os.path.join(self.gh, "my-repo")
        os.makedirs(repo)
        outside = tempfile.mkdtemp(prefix="outside-home-")
        try:
            escape = os.path.join(self.gh, "escape-link")
            os.symlink(outside, escape)
            found = {c["real"] for c in policy.peer_checkouts()}
            self.assertIn(os.path.realpath(repo), found)
            self.assertNotIn(os.path.realpath(outside), found)
        finally:
            shutil.rmtree(outside, ignore_errors=True)


class CompositePeerLedgerTest(PeerRpcBase):
    def test_composite_peer_key_isolates_peers_and_devices_and_flushes_without_open_projects(self):
        self.write_identity("mac-b")
        rpcs = rpc.Rpcs("mac-b")
        now_iso = sminos.now(ms=True)
        same_op = "shared-op-id-00000001"
        peer_a = "ref_peer_a_0000000001"
        peer_b = "ref_peer_b_0000000001"

        # Seed a human-device entry under bare `same_op`
        rpcs.ledger.put(same_op, {
            "project": "proj-dev", "rpc": "steer", "session": None, "at": time.time(),
            "nonce": "dev-nonce-000000000001", "op_created": time.time(), "opId": same_op,
            "outcome": rpc.done({"from": "device"}), "done_at": time.time(), "acked": False,
        })

        # Tombstone same_op for peer_b ONLY — must not affect device or peer_a!
        t_b = rpcs.tombstone(same_op, time.time(), peer=peer_b)
        self.assertTrue(t_b["ok"])
        self.assertEqual(rpcs.query(same_op)["state"], "done")
        self.assertEqual(rpcs.query(same_op, peer=peer_a)["state"], "not-received")
        self.assertEqual(rpcs.query(same_op, peer=peer_b)["state"], "not-received")

        # Execute peer.spawn under peer_a with same_op (mocking run_peer_exec)
        here = types.SimpleNamespace(project=lambda pid: None, has_session=lambda p, s: False,
                                     record=lambda s: None, checkouts=lambda p: [])
        with mock.patch.object(rpc, "run_peer_exec", return_value=rpc.done({"session": str(uuid.uuid4()), "alias": "w1"})):
            rpcs.receive({
                "rpc": "peer.spawn", "peer": peer_a, "project": "", "machine": "mac-b",
                "opId": same_op, "opCreated": now_iso, "created": now_iso,
                "nonce": "peer-a-nonce-00000001", "fingerprint": "fp-a",
                "args": {"task": "hello", "permission_mode": "auto"},
            }, here)
            # Wait for worker thread to settle
            deadline = time.time() + 5.0
            while rpcs.query(same_op, peer=peer_a)["state"] != "done" and time.time() < deadline:
                rpcs.take()
                time.sleep(0.02)
        self.assertEqual(rpcs.query(same_op, peer=peer_a)["state"], "done")
        self.assertEqual(rpcs.query(same_op)["outcome"]["result"], {"from": "device"})

        # Flush results with EMPTY opened pids set -> peer_a result STILL flushes with peer + raw opId!
        frames = rpcs.results(set(), False)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["peer"], peer_a)
        self.assertEqual(frames[0]["opId"], same_op)
        self.assertEqual(frames[0]["outcome"]["state"], "done")

        # Ack peer_a result -> does NOT ack bare device op!
        rpcs.ack({"opId": same_op, "peer": peer_a, "nonce": "peer-a-nonce-00000001"})
        self.assertEqual(rpcs.results(set(), True), [])
        self.assertEqual(len(rpcs.results({"proj-dev"}, True)), 1)

        # Peer_b re-sending tombstoned op is refused tombstoned
        rpcs.receive({
            "rpc": "peer.spawn", "peer": peer_b, "project": "", "machine": "mac-b",
            "opId": same_op, "opCreated": now_iso, "created": now_iso,
            "nonce": "peer-b-nonce-00000001", "fingerprint": "fp-b",
            "args": {"task": "hello", "permission_mode": "auto"},
        }, here)
        loose_frames = rpcs.results(set(), False)
        self.assertEqual(len(loose_frames), 1)
        self.assertEqual(loose_frames[0]["peer"], peer_b)
        self.assertEqual(loose_frames[0]["outcome"]["error"]["code"], "tombstoned")

    def test_peer_spawn_refuses_disabled_policy_and_ceiling_below_auto(self):
        self.write_identity("mac-b")
        rpcs = rpc.Rpcs("mac-b")
        now_iso = sminos.now(ms=True)
        here = types.SimpleNamespace(project=lambda pid: None, has_session=lambda p, s: False,
                                     record=lambda s: None, checkouts=lambda p: [])

        # Disable peer-rpc -> peer-rpc-disabled
        policy.write({"read_only": False, "allow_peer_rpc": False})
        rpcs.receive({
            "rpc": "peer.spawn", "peer": "ref_peer_a_0000000001", "project": "", "machine": "mac-b",
            "opId": "peer-dis-000000000001", "opCreated": now_iso, "created": now_iso,
            "nonce": "nonce-dis-00000000001", "fingerprint": "fp1",
            "args": {"task": "hi"},
        }, here)
        q1 = rpcs.query("peer-dis-000000000001", peer="ref_peer_a_0000000001")
        self.assertEqual(q1["state"], "refused")
        self.assertEqual(q1["outcome"]["error"]["code"], "peer-rpc-disabled")

        # Re-enable peer-rpc, set ceiling=default, omit permission_mode (defaults to 'auto') -> refused ceiling!
        policy.write({"read_only": False, "ceiling": "default", "allow_peer_rpc": True})
        rpcs.receive({
            "rpc": "peer.spawn", "peer": "ref_peer_a_0000000001", "project": "", "machine": "mac-b",
            "opId": "peer-ceil-00000000001", "opCreated": now_iso, "created": now_iso,
            "nonce": "nonce-ceil-0000000001", "fingerprint": "fp2",
            "args": {"task": "hi"},
        }, here)
        q2 = rpcs.query("peer-ceil-00000000001", peer="ref_peer_a_0000000001")
        self.assertEqual(q2["state"], "refused")
        self.assertEqual(q2["outcome"]["error"]["code"], "ceiling")


class ListEnvStalenessAndReadinessTest(PeerRpcBase):
    def test_staleness_guard_and_all_independent_readiness_gates(self):
        self.write_identity("mac-a")
        proj_dir = os.path.join(self.gh, "alpha")
        os.makedirs(proj_dir)
        sminos.write_json(os.path.join(proj_dir, ".smns"), {
            "project": "proj-alpha", "name": "alpha", "hub": {"org": "org-1", "url": "https://hub.example"},
        })
        os.chdir(proj_dir)
        sid = str(uuid.uuid4())
        proj = sminos.resolve_project(proj_dir)
        sminos.project_path(proj, "log")
        sminos.log_append(proj, sminos.writer_id(sid), "joined", session=sid, alias="caller", cwd=proj_dir, opened="human")
        with open(os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid()), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": sid, "cwd": proj_dir, "startedAt": 1}, f)
        sminos.records_module().establish(sid, {
            **sminos.records_module().default_provenance("hook"),
            "basis": "hook", "source": "hook", "access": sminos.audience_module().DEFAULT_ACCESS,
            "shares": [], "origin": {"kind": "human"},
        })
        sock_path = os.path.join(self.tmp, "rl10.sock")
        self.write_rl10(sock_path)

        # 1. hub_connected=False -> stale note, only local row
        sminos.write_json(sminos.org_path(), {"hub_connected": False, "projects": [], "machines": [
            {"name": "mac-b", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
             "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
        ]})
        with mock.patch.object(sat, "daemon_runs", return_value=True):
            _, rows, notes = sat.hosts_view(sid)
            self.assertEqual([r["machine"] for r in rows], ["mac-a"])
            self.assertTrue(any("disconnected" in n for n in notes))

        # 2. daemon not running -> stale note
        sminos.write_json(sminos.org_path(), {"hub_connected": True, "projects": [], "machines": []})
        with mock.patch.object(sat, "daemon_runs", return_value=False):
            _, rows, notes = sat.hosts_view(sid)
            self.assertEqual([r["machine"] for r in rows], ["mac-a"])
            self.assertTrue(any("daemon" in n for n in notes))

        # 3. Fresh hub presence: check every independent readiness gate
        sminos.write_json(sminos.org_path(), {
            "hub_connected": True,
            "projects": [],
            "machines": [
                {"name": "mac-a", "ref": "r-a", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
                {"name": "ok-mini", "ref": "r-ok", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True,
                 "checkouts": [{"id": "proj-alpha", "name": "alpha", "path": "/Users/new/Developer/GitHub/alpha"}]},
                {"name": "no-ep", "ref": "r-1", "online": True, "endpoint_peer_rpc": False, "sminos_peer_rpc": False,
                 "read_only": None, "allow_peer_rpc": None, "ceiling": None, "owner_eligible": True},
                {"name": "no-sm", "ref": "r-2", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": False,
                 "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
                {"name": "ro-host", "ref": "r-3", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": True, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
                {"name": "off-rpc", "ref": "r-4", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": False, "allow_peer_rpc": False, "ceiling": "auto", "owner_eligible": True},
                {"name": "not-own", "ref": "r-5", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": False},
                {"name": "low-ceil", "ref": "r-6", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
                 "read_only": False, "allow_peer_rpc": True, "ceiling": "acceptEdits", "owner_eligible": True},
                {"name": "offline-vm", "ref": "r-7", "online": False, "seen": "2026-12-19T00:00:00Z"},
            ],
        })
        with mock.patch.object(sat, "daemon_runs", return_value=True):
            _, rows, notes = sat.hosts_view(sid)
            self.assertEqual(notes, [])
            by_name = {r["machine"]: r for r in rows}
            self.assertTrue(by_name["ok-mini"]["start"])
            self.assertEqual(by_name["ok-mini"]["checkouts"][0]["id"], "proj-alpha")
            self.assertIn("mawsd endpoint needs upgrade", by_name["no-ep"]["why"])
            self.assertIn("sminos daemon", by_name["no-sm"]["why"])
            self.assertIn("read-only", by_name["ro-host"]["why"])
            self.assertIn("peer-rpc disabled", by_name["off-rpc"]["why"])
            self.assertIn("owner-eligible", by_name["not-own"]["why"])
            self.assertIn("below auto", by_name["low-ceil"]["why"])
            self.assertIn("offline", by_name["offline-vm"]["why"])


class PeerDoorRecoveryAndStopTest(PeerRpcBase):
    def setUp(self):
        super().setUp()
        self.write_identity("mac-a")
        self.proj_dir = os.path.join(self.gh, "alpha")
        os.makedirs(self.proj_dir)
        sminos.write_json(os.path.join(self.proj_dir, ".smns"), {
            "project": "proj-alpha", "name": "alpha", "hub": {"org": "org-1", "url": "https://hub.example"},
        })
        os.chdir(self.proj_dir)
        self.sid = str(uuid.uuid4())
        os.environ["CLAUDE_CODE_SESSION_ID"] = self.sid
        self.proj = sminos.resolve_project(self.proj_dir)
        sminos.project_path(self.proj, "log")
        sminos.log_append(self.proj, sminos.writer_id(self.sid), "joined", session=self.sid, alias="caller", cwd=self.proj_dir, opened="human")
        with open(os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid()), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": self.sid, "cwd": self.proj_dir, "startedAt": 1}, f)
        sminos.records_module().establish(self.sid, {
            **sminos.records_module().default_provenance("hook"),
            "basis": "hook", "source": "hook", "access": sminos.audience_module().DEFAULT_ACCESS,
            "shares": [], "origin": {"kind": "human"},
        })
        sminos.write_json(sminos.org_path(), {
            "hub_connected": True,
            "projects": [],
            "machines": [
                {"name": "mac-a", "ref": "ref_self_00000000000001", "online": True},
                {"name": "mac-b", "ref": "ref_macb_00000000000001", "online": True},
            ],
        })

    def test_spawn_on_recovers_done_and_atomic_tombstone_after_drop(self):
        sock_path = os.path.join(self.tmp, "door1.sock")
        _, token = self.write_rl10(sock_path)
        remote_sid = str(uuid.uuid4())

        # Case 1: peer-rpc drops mid-flight, peer-query recovers 'done' (no duplicate spawn!)
        def handle_done(frame):
            if frame["t"] == "peer-rpc":
                return "DROP"
            if frame["t"] == "peer-query":
                return {
                    "t": "peer-result", "id": frame["id"], "targetRef": frame["targetRef"],
                    "opId": frame["opId"], "state": "done",
                    "outcome": rpc.done({
                        "session": remote_sid, "short": remote_sid[:8], "alias": "w1",
                        "machine": "mac-b", "cwd": "/Users/new/Developer/GitHub/alpha",
                        "project": {"id": "proj-alpha", "name": "alpha"},
                    }),
                }
            return None

        srv = FakePeerDoorServer(sock_path, token, handle_done)
        try:
            a = types.SimpleNamespace(alias="w1", task="do work", cwd="", worktree="", brief="",
                                      model="", effort="", permission_mode="auto", channel=None,
                                      no_channel=False, implicit_channel=None, agent="", on="mac-b")
            track = {}
            res = peer.spawn_on(a, track=track)
            self.assertEqual(res["session"], remote_sid)
            self.assertEqual(len([r for r in srv.requests if r["t"] == "peer-rpc"]), 1)
            self.assertEqual(srv.requests[0]["caller"], {"session": self.sid})
            q_reqs = [r for r in srv.requests if r["t"] == "peer-query"]
            self.assertEqual(len(q_reqs), 1)
            self.assertEqual(q_reqs[0]["targetRef"], "ref_macb_00000000000001")
        finally:
            srv.close()

        # Case 2: peer-rpc returns state='unknown', peer-query returns 'not-received', peer-tombstone ok=True -> NOT unknown!
        sock_path2 = os.path.join(self.tmp, "door2.sock")
        _, token2 = self.write_rl10(sock_path2)

        def handle_tombstone(frame):
            if frame["t"] == "peer-rpc":
                return {"t": "peer-result", "id": frame["id"], "targetRef": "ref_macb_00000000000001",
                        "opId": frame["opId"], "state": "unknown", "code": "channel-closed", "message": "cut"}
            if frame["t"] == "peer-query":
                return {"t": "peer-result", "id": frame["id"], "targetRef": frame["targetRef"],
                        "opId": frame["opId"], "state": "not-received"}
            if frame["t"] == "peer-tombstone":
                return {"t": "peer-result", "id": frame["id"], "targetRef": frame["targetRef"],
                        "opId": frame["opId"], "ok": True, "state": "tombstoned"}
            return None

        srv2 = FakePeerDoorServer(sock_path2, token2, handle_tombstone)
        try:
            track2 = {}
            with self.assertRaises(SystemExit) as cm:
                peer.spawn_on(a, track=track2)
            self.assertEqual(cm.exception.code, 1)
            self.assertFalse(track2.get("unknown"))
            self.assertIn("tombstone", track2["said"])
            self.assertEqual([r["t"] for r in srv2.requests], ["peer-rpc", "peer-query", "peer-tombstone"])
            self.assertEqual(srv2.requests[2]["targetRef"], "ref_macb_00000000000001")
        finally:
            srv2.close()

        # Case 3: peer-tombstone fails (ok=False) -> MUST preserve track["unknown"] = True!
        sock_path3 = os.path.join(self.tmp, "door3.sock")
        _, token3 = self.write_rl10(sock_path3)

        def handle_tombstone_fail(frame):
            if frame["t"] == "peer-rpc":
                return "DROP"
            if frame["t"] == "peer-query":
                return {"t": "peer-result", "id": frame["id"], "targetRef": frame["targetRef"],
                        "opId": frame["opId"], "state": "not-received"}
            if frame["t"] == "peer-tombstone":
                return {"t": "peer-result", "id": frame["id"], "targetRef": frame["targetRef"],
                        "opId": frame["opId"], "ok": False, "state": "unavailable"}
            return None

        srv3 = FakePeerDoorServer(sock_path3, token3, handle_tombstone_fail)
        try:
            track3 = {}
            with self.assertRaises(SystemExit):
                peer.spawn_on(a, track=track3)
            self.assertTrue(track3.get("unknown"))
        finally:
            srv3.close()

    def test_remote_halt_retire_and_stop_thread_dispatch_peer_stop(self):
        sock_path = os.path.join(self.tmp, "door-stop.sock")
        _, token = self.write_rl10(sock_path)
        remote_sid = str(uuid.uuid4())
        remote_tid = str(uuid.uuid4())
        # Append a remote member row on mac-b to proj-alpha
        sminos.log_append(self.proj, "mac-b/" + remote_sid, "joined", session=remote_sid, alias="rworker", cwd="/Users/new/Developer/GitHub/alpha", machine="mac-b", thread=remote_tid, opened="spawned")
        sminos.forget_caches()

        def handle_stop(frame):
            if frame["t"] == "peer-rpc":
                return {
                    "t": "peer-result", "id": frame["id"], "targetRef": "ref_macb_00000000000001",
                    "opId": frame["opId"], "state": "done",
                    "outcome": rpc.done({"mode": frame["args"]["mode"], "session": remote_sid,
                                         "thread": remote_tid, "alias": "rworker", "machine": "mac-b",
                                         "purged": bool(frame["args"].get("purge"))}),
                }
            return None

        srv = FakePeerDoorServer(sock_path, token, handle_stop)
        try:
            # 1. StopThread door (`sminos stop-thread --mode halt @rworker`)
            sminos.main(["stop-thread", "--mode", "halt", "@rworker"])
            # 2. CLI `sminos halt @rworker`
            sminos.main(["halt", "@rworker"])
            # 3. CLI `sminos retire rworker --purge`
            sminos.main(["retire", "rworker", "--purge"])

            self.assertEqual(len(srv.requests), 3)
            for req, mode, purge in zip(srv.requests, ("halt", "halt", "retire"), (False, False, True)):
                self.assertEqual(req["rpc"], "peer.stop")
                self.assertEqual(req["caller"], {"session": self.sid})
                self.assertEqual(req["args"]["mode"], mode)
                self.assertEqual(req["args"]["session"], remote_sid)
                self.assertEqual(req["args"]["thread"], remote_tid)
                self.assertEqual(req["args"]["project"], "proj-alpha")
                self.assertEqual(req["args"]["purge"], purge)
        finally:
            srv.close()


class TargetExecutorTest(PeerRpcBase):
    def test_exec_spawn_validates_cwd_and_stamps_rpc_nonce_and_reconciles(self):
        self.write_identity("mac-b")
        other_repo = os.path.join(self.gh, "other-repo")
        os.makedirs(other_repo)
        # Non-UUID .smns project ID (Spec C3!)
        sminos.write_json(os.path.join(other_repo, ".smns"), {
            "project": "custom-non-uuid-proj", "name": "other-repo",
            "hub": {"org": "org-1", "url": "https://hub.example"},
        })

        # 1. Unknown/outside checkout refused with unknown-checkout
        bad = peer._exec_spawn({
            "op": "peer:ref_a_00000001:op0000000000000001",
            "args": {"task": "hi", "cwd": "/etc", "org": "org-1", "permission_mode": "auto"},
        })
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "unknown-checkout")

        # 2. Valid cross-repo explicit cwd with non-UUID project calls spawn_here with rpc_nonce stamp
        new_sid = str(uuid.uuid4())
        captured = {}

        def fake_spawn_here(a, asked=None, track=None, thread=None):
            captured["cwd"] = a.cwd
            captured["stamp"] = a.stamp
            captured["mode"] = a.permission_mode
            proj = sminos.resolve_project(a.cwd)
            # Write a seat record carrying rpc_nonce to test crash reconciliation too!
            seat_id = new_sid
            sminos.write_json(sminos.meta_path(seat_id), {
                "seat_id": seat_id, "group": "other-repo", "alias": a.alias,
                "current": new_sid, "sessions": [new_sid], "cwd": a.cwd,
                "status": "working", "rpc_nonce": a.stamp[0].split("=", 1)[1],
                "engine": "claude",
            })
            return {
                "verb": "spawned", "group": "other-repo", "alias": a.alias, "short": new_sid[:8],
                "seat": seat_id, "session": new_sid, "status": "working", "cwd": a.cwd,
                "project": proj, "channels": None, "carriage": None,
            }

        op_key = "peer:ref_a_00000001:op0000000000000002"
        with mock.patch.object(sminos, "spawn_here", side_effect=fake_spawn_here):
            ok = peer._exec_spawn({
                "op": op_key,
                "args": {"alias": "worker2", "task": "build", "cwd": other_repo,
                         "org": "org-1", "permission_mode": "auto"},
            })
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(captured["cwd"], other_repo)
        self.assertEqual(captured["stamp"], ["rpc_nonce=" + op_key])
        self.assertEqual(ok["result"]["project"], {"id": "custom-non-uuid-proj", "name": "other-repo"})

        # Crash reconciliation via sminos_rpc.trace finds the exact stamped seat!
        reconciled, window = rpc.trace(op_key, {"rpc": "peer.spawn"})
        self.assertEqual(window, rpc.SPAWN_TRACE_S)
        self.assertEqual(reconciled["state"], "done")
        self.assertEqual(reconciled["result"]["session"], new_sid)

    def test_exec_stop_enforces_pinned_identity_and_non_seat_and_reconciles(self):
        self.write_identity("mac-b")
        repo = os.path.join(self.gh, "repo1")
        os.makedirs(repo)
        sminos.write_json(os.path.join(repo, ".smns"), {"project": "proj-1", "name": "repo1"})
        proj = sminos.resolve_project(repo)
        sminos.project_path(proj, "log")

        # 1. Human-opened non-seat session refused on halt with not-seat
        human_sid = str(uuid.uuid4())
        sminos.log_append(proj, sminos.writer_id(human_sid), "joined", session=human_sid, alias="human1", cwd=repo, opened="human")
        sminos.forget_caches()
        res_ns = peer._exec_stop({"op": "peer:r:op1", "args": {"mode": "halt", "session": human_sid, "thread": "", "project": "proj-1"}})
        self.assertFalse(res_ns["ok"])
        self.assertEqual(res_ns["code"], "not-seat")

        # 2. Seat that moved to a successor session refused with changed
        old_sid = str(uuid.uuid4())
        cur_sid = str(uuid.uuid4())
        os.makedirs(sminos.root(), exist_ok=True)
        sminos.write_json(sminos.meta_path(old_sid), {
            "seat_id": old_sid, "group": "repo1", "alias": "w1", "current": cur_sid,
            "sessions": [old_sid, cur_sid], "cwd": repo, "status": "stopped", "engine": "claude",
        })
        res_moved = peer._exec_stop({"op": "peer:r:op2", "args": {"mode": "halt", "session": old_sid, "thread": old_sid, "project": "proj-1"}})
        self.assertFalse(res_moved["ok"])
        self.assertEqual(res_moved["code"], "changed")

        # 3. Crash reconciliation for peer.stop sees already-stopped seat as done!
        reconciled, _ = rpc.trace("peer:r:op3", {
            "rpc": "peer.stop", "stop_session": cur_sid, "stop_thread": old_sid, "stop_mode": "halt",
        })
        self.assertEqual(reconciled["state"], "done")
        self.assertEqual(reconciled["result"]["mode"], "halt")


if __name__ == "__main__":
    unittest.main()
