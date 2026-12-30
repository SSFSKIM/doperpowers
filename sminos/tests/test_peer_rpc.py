#!/usr/bin/env python3
"""Phase 3 Track B tests: peer-machine RL2 RPC, composite peer ledger isolation,
allow_peer_rpc policy, hub-only ListEnv staleness & readiness, RL10 peer-hello door
recovery (peer-query + atomic peer-tombstone), and isolated peer.spawn / peer.stop executors."""

import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import io
import json
from pathlib import Path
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

    def __init__(self, sock_path, token, handler, hello_within=2.0, turned_away=0):
        """`hello_within`: how long a connection has for its first line, as the endpoint's HELLO_MS; `turned_away`:
        how many connections are closed as they come, before any is served."""
        self.sock_path = sock_path
        self.hello_within, self.turned_away, self.accepted = hello_within, turned_away, 0
        self.token = token
        self.handler = handler
        self.capabilities = ["peer-caller"]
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
            self.accepted += 1
            if self.accepted <= self.turned_away:
                conn.close()
                continue
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        buf = b""
        welcomed = False
        conn.settimeout(min(2.0, self.hello_within))
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(65536)
                except socket.timeout:
                    if not welcomed:
                        return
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
                        if self.capabilities is not None:
                            w["capabilities"] = self.capabilities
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
        self.original = os.getcwd()
        self.tmp = tempfile.mkdtemp(prefix="smpeer-", dir="/tmp")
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
        os.environ.pop("CLAUDE_CONFIG_DIR", None)   # the engine's config is this home's, never the caller's profile
        sminos.forget_caches()

    def tearDown(self):
        os.chdir(self.original)
        os.environ.clear()
        os.environ.update(self._env)
        sminos.forget_caches()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_identity(self, name="mac-a", org="org-1"):
        sminos.write_json(os.path.join(self.sminos_home, "daemon", "identity.json"), {
            "org": org, "hub": "https://hub.example", "name": name, "ref": CALLER if name == "mac-a" else "ref_" + name + "_0000000001",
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

    def results(self, *ops, session=None):
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID=self.sid if session is None else session)
        r = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "peer-result", "--json", *ops],
                           capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["operations"]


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

    def test_unrecognized_settings_and_corrupt_policy_never_grant_a_peer_mode(self):
        settings = os.path.join(self.home, ".claude", "settings.json")
        sminos.write_json(settings, {"permissions": {"defaultMode": "typo"}})
        self.assertEqual(policy.admit_peer_mode("plan")[0], "above-ceiling")
        sminos.write_json(settings, {"permissions": {"defaultMode": "bypassPermissions"}})
        policy.write({"ceiling": "typo"})
        self.assertEqual(policy.admit_peer_mode("plan")[0], "above-ceiling")

    def test_peer_checkouts_allows_github_children_and_blocks_escaping_symlinks(self):
        repo = os.path.join(self.gh, "my-repo")
        os.makedirs(repo)
        self.write_identity()
        sminos.write_json(os.path.join(repo, ".smns"), {"project": "repo", "name": "repo",
                                                        "hub": {"org": "org-1", "url": "https://hub.example"}})
        sminos.write_json(sminos.org_path(), {"projects": [{"id": "repo"}], "machines": []})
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
        self.assertEqual(t_b, {"ok": True, "state": "tombstoned"})
        self.assertEqual(rpcs.query(same_op)["state"], "done")
        self.assertEqual(rpcs.query(same_op, peer=peer_a)["state"], "not-received")
        self.assertEqual(rpcs.query(same_op, peer=peer_b)["state"], "not-received")

        # A real target executor answers peer_a's same op independently:
        # no such seat, but a claimed and completed attempt (not a tombstone).
        here = types.SimpleNamespace(record=lambda s: None)
        sid = str(uuid.uuid4())
        rpcs.receive({
            "rpc": "peer.stop", "peer": peer_a, "project": "proj-alpha", "machine": "mac-b",
            "opId": same_op, "opCreated": now_iso, "created": now_iso,
            "nonce": "peer-a-nonce-00000001", "fingerprint": "fp-a",
            "args": {"mode": "halt", "session": sid, "thread": sid},
        }, here)
        deadline = time.time() + 5.0
        while rpcs.query(same_op, peer=peer_a)["state"] == "in-progress" and time.time() < deadline:
            rpcs.take()
            time.sleep(0.02)
        self.assertEqual(rpcs.query(same_op, peer=peer_a)["state"], "done")
        self.assertEqual(rpcs.query(same_op)["outcome"]["result"], {"from": "device"})

        # Flush results with EMPTY opened pids set -> peer_a result STILL flushes with peer + raw opId!
        frames = rpcs.results(set(), False)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["peer"], peer_a)
        self.assertEqual(frames[0]["opId"], same_op)
        self.assertEqual(frames[0]["outcome"]["error"]["code"], "not-seat")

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

    def test_same_op_and_nonce_acks_and_loose_results_stay_with_their_sender(self):
        r = rpc.Rpcs("mac-b")
        op, nonce = "common-operation-1234", "common-nonce-00000001"
        peers = [None, "ref_mac_a_000001", "ref_mac_c_000001"]
        for owner in peers:
            r.ledger.put(rpc.scope_op(op, owner), {"at": time.time(), "project": "p", "nonce": nonce,
                         "opId": op, "outcome": rpc.done({"sender": owner}), **({"peer": owner} if owner else {})})
        frames = r.results({"p"}, False)
        self.assertEqual(len(frames), 3)
        r.sending([frames[0]])
        self.assertEqual(len(r.results({"p"}, False)), 2)
        r.ack({"peer": peers[1], "opId": op, "nonce": "wrong"})
        self.assertEqual(len(r.results({"p"}, True)), 3)
        r.ack({"peer": peers[2], "opId": op, "nonce": nonce})
        self.assertEqual([f.get("peer") for f in r.results({"p"}, True)], peers[:2])
        for owner in peers[1:]:
            r.refuse_loose({"peer": owner, "project": "p", "nonce": nonce, "opId": op}, "stale", "no")
        self.assertEqual(len(r.results({"p"}, True)), 4)
        r.ack({"peer": peers[1], "nonce": nonce, "opId": op})
        self.assertEqual([f.get("peer") for f in r.results({"p"}, True)], peers)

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
        self.assertEqual(q2["outcome"]["error"]["code"], "above-ceiling")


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

        # 1. hub_connected=False -> stale note, cached hosts still shown
        sminos.write_json(sminos.org_path(), {"hub_connected": False, "projects": [], "machines": [
            {"name": "mac-b", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
             "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
        ]})
        with mock.patch.object(sat, "daemon_runs", return_value=True):
            _, rows, notes = sat.hosts_view(sid)
            self.assertEqual([r["machine"] for r in rows], ["mac-a", "mac-b"])
            self.assertFalse(rows[1]["start"])
            self.assertIn("disconnected", rows[1]["why"])
            self.assertTrue(any("disconnected" in n for n in notes))

        # 1b. An endpoint that sends no hub_connected at all predates peer presence: said so, not "disconnected".
        sminos.write_json(sminos.org_path(), {"projects": [], "machines": [
            {"name": "mac-b", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
             "read_only": False, "allow_peer_rpc": True, "ceiling": "auto", "owner_eligible": True},
        ]})
        with mock.patch.object(sat, "daemon_runs", return_value=True):
            _, rows, notes = sat.hosts_view(sid)
            self.assertFalse(rows[1]["start"])
            self.assertIn("does not report hub presence", rows[1]["why"])
            self.assertFalse(any("disconnected" in n for n in notes))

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
                {"name": "ok-mini", "ref": "ref_ok_0000000001", "online": True, "endpoint_peer_rpc": True, "sminos_peer_rpc": True,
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
            good = sminos.org_strictly()["machines"][1]
            for key in ("read_only", "allow_peer_rpc", "owner_eligible"):
                self.assertFalse(sat._peer_readiness({**good, key: None})[0])
            self.assertIn("declared checkout for alpha", by_name["ok-mini"]["how"])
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

        # Case 2: the current ledger fenced the op, but cannot speak for an earlier ledger.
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
            self.assertTrue(track2.get("unknown"))
            self.assertIn("sminos peer-result " + track2["op_id"], track2["said"])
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
            self.assertIn(track3["op_id"], track3["said"])
            self.assertIn(track3["target_ref"], track3["said"])
        finally:
            srv3.close()

    def door(self, name, **how):
        sock_path = os.path.join(self.tmp, name)
        _, token = self.write_rl10(sock_path)
        srv = FakePeerDoorServer(sock_path, token, lambda f: {"t": "peer-result", "id": f["id"], "state": "done"}, **how)
        self.addCleanup(srv.close)
        return srv

    def test_the_hello_is_ready_before_the_connection_whose_wait_for_it_is_bounded(self):
        """The wire codec's first use can take longer than the endpoint gives a connection for its hello."""
        srv, lines, slow = self.door("slow.sock", hello_within=0.4), peer._wire_lines, [0.9]

        def late(frame, **kw):
            time.sleep(slow.pop() if slow else 0)
            return lines(frame, **kw)

        with mock.patch.object(peer, "_wire_lines", side_effect=late), peer.PeerDoorClient(timeout=5) as door:
            self.assertEqual(door.request({"t": "peer-query"})["state"], "done")
        self.assertEqual((srv.accepted, slow), (1, []))

    def test_a_door_that_did_not_open_is_tried_again_and_the_operation_sent_once(self):
        srv = self.door("busy.sock", turned_away=2)
        with mock.patch.object(peer, "DOOR_PAUSES_S", (0.01, 0.01)), peer.PeerDoorClient(timeout=5) as door:
            self.assertEqual(door.request({"t": "peer-rpc"})["state"], "done")
        self.assertEqual((srv.accepted, [r["t"] for r in srv.requests]), (3, ["peer-rpc"]))

        shut = self.door("shut.sock", turned_away=99)
        with mock.patch.object(peer, "DOOR_PAUSES_S", (0.01, 0.01)), self.assertRaises(peer.PeerDoorError) as said:
            peer.PeerDoorClient(timeout=5).__enter__()
        self.assertEqual((said.exception.code, said.exception.ambiguous, shut.accepted), ("door-closed", False, 3))
        # Said of the door alone: a recovery opens it too, after its operation was sent.
        self.assertNotIn("nothing was sent", said.exception.message)
        identity = {"op_id": "peer-x", "op_created": "now", "target_ref": "ref_macb_00000000000001"}
        with mock.patch.object(peer, "DOOR_PAUSES_S", (0.01, 0.01)):
            ok, code, words = peer._dispatch("peer.spawn", {}, "", "", identity, 5)
        self.assertEqual((ok, code), (False, "door-closed"))
        self.assertIn("nothing was sent", words)

    def test_a_door_whose_endpoint_restarts_is_tried_again_and_one_never_served_is_not(self):
        srv, where = self.door("again.sock", turned_away=1), rl10.find()
        with mock.patch.object(peer, "DOOR_PAUSES_S", (0.01, 0.01)), \
                mock.patch.object(rl10, "find", side_effect=[where, None, where]), peer.PeerDoorClient(timeout=5):
            self.assertEqual(srv.accepted, 2)
        with mock.patch.object(rl10, "find", side_effect=[None]), self.assertRaises(peer.PeerDoorError) as said:
            peer.PeerDoorClient(timeout=5).__enter__()
        self.assertEqual(said.exception.code, "no-endpoint")

    def test_cut_stop_survives_sender_exit_and_only_its_caller_can_find_and_fence_it(self):
        srv = self.door("stop.sock")
        sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
        # The sender dies just after the request goes out, before receiving even an id.
        class Cut(peer.PeerDoorClient):
            def _recv(self, timeout):
                reply = super()._recv(timeout)
                if self.welcome:
                    raise KeyboardInterrupt()
                return reply

        with mock.patch.object(peer, "PeerDoorClient", Cut), self.assertRaises(KeyboardInterrupt):
            peer.stop_remote("mac-b", "halt", sid, tid, "proj-alpha", caller_session=self.sid)
        rows = self.results()
        self.assertEqual(len(rows), 1)
        sent, = srv.requests
        op = sent["opId"]
        self.assertEqual((rows[0]["id"], rows[0]["action"], rows[0]["session"], rows[0]["outcome"]),
                         (op, "halt", sid, "unknown"))
        other = str(uuid.uuid4())
        self.assertEqual(self.results(session=other), [])
        self.assertEqual(self.results(op, session=other), self.results("peer-" + "a" * 32, session=other))
        self.assertEqual(self.results(op, session=""), [])
        self.assertEqual(srv.requests, [sent])

        def missing(frame):
            return {"t": "peer-result", "id": frame["id"], "opId": op, "targetRef": TARGET,
                    **({"state": "not-received"} if frame["t"] == "peer-query" else {"state": "tombstoned", "ok": True})}
        srv.handler = missing
        self.assertEqual(self.results(op)[0]["outcome"], "unknown")
        self.assertEqual(self.results()[0]["outcome"], "unknown")
        self.assertEqual([f["t"] for f in srv.requests], ["peer-rpc", "peer-query", "peer-tombstone"])
        for f in srv.requests[1:]:
            for k in ("targetRef", "opId", "opCreated", "caller"):
                self.assertEqual(f[k], sent[k])

    def test_old_door_can_act_but_not_recover_for_a_session(self):
        srv = self.door("old.sock")
        srv.capabilities = None
        sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
        def done(f):
            return dict(t="peer-result", id=f["id"], opId=f["opId"], targetRef=TARGET, state="done",
                        outcome=rpc.done(dict(mode="halt", session=sid, thread=tid, purged=False)))
        srv.handler = lambda f: "DROP" if f["t"] == "peer-rpc" else done(f)
        err = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(err):
            peer.stop_remote("mac-b", "halt", sid, tid, "proj-alpha", caller_session=self.sid)
        sent, = srv.requests
        op = sent["opId"]
        self.assertIn("outcome unknown for opId %s on targetRef %s" % (op, TARGET), err.getvalue())
        self.assertIn("sminos peer-result " + op, err.getvalue())
        self.assertEqual(self.results(op)[0]["outcome"], "unknown")
        self.assertEqual(srv.requests, [sent])
        # A caller-less CLI query still works. An upgrade lets the original session ask, too.
        self.assertEqual(peer.recover_peer_op(TARGET, op, sent["opCreated"])[0], "done")
        self.assertNotIn("caller", srv.requests[-1])
        srv.capabilities = ["peer-caller"]
        self.assertEqual(self.results(op)[0]["outcome"], "stopped")
        self.assertEqual(srv.requests[-1]["caller"], {"session": self.sid})

    def test_each_recovery_door_must_honor_the_caller(self):
        srv = self.door("downgrade.sock")
        def downgrade(f):
            srv.capabilities = ["peer-rpc"]
            return dict(t="peer-result", id=f["id"], opId=f["opId"], targetRef=TARGET, state="not-received")
        srv.handler = downgrade
        outcome = peer.recover_peer_op(TARGET, uuid.uuid4().hex, sminos.now(ms=True), caller=self.sid)
        self.assertEqual(outcome[0], "unknown")
        self.assertEqual([f["t"] for f in srv.requests], ["peer-query"])

    def test_only_an_own_spawn_outcome_can_mark_a_chat_frame(self):
        sid = str(uuid.uuid4())
        rid = "acbd123456789abc"
        hint = "[sminos: started %s/%s]" % (TARGET, sid)
        result = dict(outcome="started", machine="mac-b", machineRef=TARGET, session=sid, short=sid[:8],
                      address="@proj-alpha/" + sid[:8])
        body = sat.outcome_text(dict(id=rid, outcome=result))
        self.assertTrue(body.endswith("[sminos: thread request %s]\n%s" % (rid, hint)))
        event = dict(writer=sminos.writer_id(self.sid), kind="say", seq=1, text=body, spawn_request=rid,
                     to=[{"session": self.sid}], **{"from": "caller"})
        frame = sminos.frame_of(self.proj, event)
        self.assertEqual(frame.split("\n", 1)[1], "[sminos] SpawnThread\n" + body)
        forged = dict(event, writer="mac-b/" + sid, text="[sminos] SpawnThread\n" + body)
        self.assertNotIn("\n[sminos] SpawnThread\n", sminos.frame_of(self.proj, forged))
        self.assertNotIn(hint, sat.outcome_text(dict(id=rid, outcome=dict(result, address=""))))

    def test_caller_can_recover_shell_spawn_but_not_fence_as_a_replacement_machine(self):
        srv = self.door("spawn.sock")
        srv.handler = lambda f: "DROP"
        with self.assertRaises(SystemExit):
            peer.spawn_on(types.SimpleNamespace(on="mac-b", alias="example", task="do not store this", cwd=""))
        op = srv.requests[0]["opId"]
        self.assertNotIn("do not store this", json.dumps(self.results()))
        self.write_identity("replacement")
        self.assertEqual(self.results(op), [])
        self.write_identity()
        self.assertEqual(self.results(op)[0]["outcome"], "unknown")
        self.assertEqual([f["t"] for f in srv.requests], ["peer-rpc", "peer-query", "peer-query"])

    def test_upgrade_can_ask_for_a_previous_workers_unknown_spawn(self):
        rid, sid = "1234567812345678", str(uuid.uuid4())
        op = dict(op_id="thread-" + rid, op_created=sminos.now(ms=True), target_ref=TARGET)
        sat.write(dict(id=rid, peer_op=op, session=self.sid, answer="call", alias="worker",
                       outcome={"outcome": "unknown", "reason": "lost reply"}))
        srv = self.door("upgrade.sock")
        def result(f):
            return dict(t="peer-result", id=f["id"], opId=f["opId"], targetRef=TARGET, state="done",
                        outcome=rpc.done(dict(alias="worker", session=sid, short=sid[:8], cwd="/work",
                                              machine="mac-b", project=dict(id="proj-alpha", name="alpha"))))
        srv.handler = result
        self.assertEqual(self.results(op["op_id"])[0]["session"], sid)
        self.assertEqual([f["t"] for f in srv.requests], ["peer-query"])

    def test_a_stop_reply_about_another_session_is_not_proof(self):
        srv = self.door("wrong.sock")
        sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
        def wrong(f):
            return dict(t="peer-result", id=f["id"], opId=f["opId"], targetRef=TARGET, state="done",
                        outcome=rpc.done(dict(mode="halt", session=str(uuid.uuid4()), thread=tid, purged=False)))
        srv.handler = wrong
        err = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(err):
            peer.stop_remote("mac-b", "halt", sid, tid, "proj-alpha", caller_session=self.sid)
        op = srv.requests[0]["opId"]
        self.assertIn("outcome unknown for opId " + op, err.getvalue())
        self.assertIn("sminos peer-result " + op, err.getvalue())
        self.assertEqual(self.results(op)[0]["outcome"], "unknown")

    def test_remote_halt_retire_and_stop_thread_dispatch_peer_stop(self):
        sock_path = os.path.join(self.tmp, "door-stop.sock")
        _, token = self.write_rl10(sock_path)
        remote_sid = str(uuid.uuid4())
        remote_tid = str(uuid.uuid4())
        # Append a remote member row on mac-b to proj-alpha
        sminos.log_append(self.proj, "mac-b/" + remote_sid, "joined", session=remote_sid, alias="rworker", cwd="/Users/new/Developer/GitHub/alpha", machine="mac-b", thread=remote_tid, seat=remote_tid, session_kind="seat")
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
        srv.capabilities = None  # Direct actions need no recovery capability.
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
                self.assertEqual(req["project"], "proj-alpha")
                self.assertEqual(req["args"].get("purge", False), purge)
        finally:
            srv.close()



CHANNEL = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"
CALLER = "ref_self_00000000000001"
TARGET = "ref_macb_00000000000001"
HUB = {"org": "org-1", "url": "https://hub.example"}


def target_door(frame):
    """The transport boundary: mac-b receives the wire args under mac-a's authenticated ref."""
    rpc.SPAWNER_WAIT_S = 1.5
    r = rpc.Rpcs("mac-b")
    op = frame["opId"]
    if frame["t"] == "peer-rpc":
        r.receive({**frame, "peer": CALLER, "project": frame.get("project", ""), "machine": "mac-b",
                   "created": sminos.now(ms=True), "nonce": uuid.uuid4().hex}, types.SimpleNamespace(record=lambda s: None))
        deadline = time.monotonic() + 12
        while r.query(op, peer=CALLER)["state"] == "in-progress" and time.monotonic() < deadline:
            r.take()
            time.sleep(.01)
        r.take()
    view = (r.tombstone if frame["t"] == "peer-tombstone" else r.query)(op, peer=CALLER)
    return {"t": "peer-result", "id": frame["id"], "opId": op, "targetRef": TARGET, **view}


class TwoHomes(PeerRpcBase):
    def setUp(self):
        super().setUp()
        self.sid = str(uuid.uuid4())
        self.write_identity()
        self.local = Path(self.gh, "alpha")
        self.repo(self.local)
        os.chdir(self.local)
        os.environ["CLAUDE_CODE_SESSION_ID"] = self.sid
        self.proj = sminos.resolve_project(str(self.local))
        sminos.project_path(self.proj, "log")
        self.join(self.sid)
        sminos.write_json(os.path.join(self.home, ".claude", "sessions", "%d.json" % os.getpid()),
                          {"pid": os.getpid(), "sessionId": self.sid, "cwd": str(self.local), "startedAt": 1})
        sminos.records_module().establish(self.sid, {
            **sminos.records_module().default_provenance("hook"), "basis": "hook", "source": "hook",
            "access": sminos.audience_module().DEFAULT_ACCESS, "shares": [], "origin": {"kind": "human"}})
        import sminos_uplink as uplink
        self.org = {"t": "org", "hub_connected": True, "machines": [
                    {"name": "mac-a", "ref": CALLER, "online": True, "seen": None},
                    {"name": "mac-b", "ref": TARGET, "online": True, "seen": None}], "projects": [
                    {"id": "proj-alpha", "name": "alpha", "kind": "hub", "retired": False},
                    {"id": "proj-beta", "name": "beta", "kind": "hub", "retired": False},
                    {"id": CHANNEL, "name": "target-channel", "kind": "hub", "retired": False},
                    {"id": "old", "kind": "hub", "name": "retired", "retired": True},
                    {"id": sminos.machine_project_id("org-1", "mac-b"), "kind": "machine", "name": "mac-b", "retired": False}]}
        uplink.keep_org(self.org, {"hub": HUB["url"], "org": "org-1"})
        sminos.channels_module().register(CHANNEL, "caller-channel")
        self.b = Path(self.tmp, "mac-b").resolve()
        self.gh_b = self.b / "Developer/GitHub"
        self.remote = self.gh_b / "different-basename"
        self.repo(self.remote)
        self.state = self.b / "sminos"
        (self.state / "daemon").mkdir(parents=True)
        (self.b / "bin").mkdir()
        (self.b / "bin/claude").symlink_to(Path(TESTS, "fake_claude.py"))
        self.env = dict(os.environ, HOME=str(self.b), SMINOS_HOME=str(self.state),
                        SMINOS_CHECKOUTS_DIR=str(self.gh_b), PATH=str(self.b / "bin") + os.pathsep + os.environ["PATH"],
                        FAKE_CLAUDE_STATE=str(self.b / "engine"), SMINOS_POLL_INTERVAL="0.02")
        self.env.pop("CLAUDE_CODE_SESSION_ID")
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            sminos.write_json(rl10.identity_path(), {"org": "org-1", "hub": HUB["url"], "name": "mac-b",
                              "ref": TARGET, "former": {}, "enrolled": sminos.now(), "cutover": sminos.now(), "build": "test"})
            uplink.keep_org(self.org, {"hub": HUB["url"], "org": "org-1"})
            policy.write({"ceiling": "bypassPermissions"})
            sminos.audience_module().keep_capabilities(["channels"])
            sminos.channels_module().register(CHANNEL, "target-channel")
            self.join(self.sid)
        sminos.forget_caches()
        sock = os.path.join(self.tmp, "door.sock")
        _, token = self.write_rl10(sock)
        self.srv = FakePeerDoorServer(sock, token, self.relay)
        self.addCleanup(self.srv.close)
        self.args = types.SimpleNamespace(on="mac-b", alias="child", task="hello", cwd="", channel=None)
        self.seen = []

    def repo(self, root, pid="proj-alpha"):
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "remote", "add", "origin", "git@example.org:Team/Alpha.git"], check=True)
        sminos.write_json(str(root / ".smns"), {"project": pid, "name": pid[5:], "hub": HUB})

    def join(self, sid):
        project = sminos.make_project("proj-alpha", "alpha", "", "", HUB)
        sminos.log_append(project, "mac-a/" + sid, "joined", machine="mac-a", session=sid,
                          cwd=str(self.local), alias="caller", opened="human", name_source="user")

    def relay(self, frame):
        r = subprocess.run([sys.executable, "-B", os.path.join(TESTS, "test_peer_rpc.py"), "--target"],
                           input=json.dumps(frame), capture_output=True, text=True, cwd=self.b, env=self.env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.seen.append(result)
        return result

    def action(self, args, name="peer.spawn", project="proj-alpha"):
        return self.relay({"id": "check", "opId": uuid.uuid4().hex, "opCreated": sminos.now(ms=True),
                           "t": "peer-rpc", "rpc": name, "project": project, "args": args})

    def test_spawn_and_stop_use_real_seat_and_immutable_phase_result(self):
        self.args.channel = [CHANNEL]
        address = "@proj-alpha/%s.sub1" % self.sid
        res = peer.spawn_on(self.args, thread={"report_to": address, "by_agent": address})
        frame = self.srv.requests[0]
        self.assertEqual(frame["project"], "proj-alpha")
        self.assertEqual(frame["args"]["remote"], "example.org/team/alpha")
        self.assertEqual(frame["args"]["channels"], [CHANNEL])
        self.assertNotIn("cwd", frame["args"])
        self.assertNotIn("thread", frame["args"])
        self.assertTrue(all(x not in ("", None) for x in frame["args"].values()))
        self.assertEqual(frame["args"]["by"]["report_to"], address)
        self.assertEqual(frame["args"]["by"]["by_agent"], address)
        self.assertEqual(res["cwd"], str(self.remote))
        self.assertEqual(res["channels"][0]["state"], "applied")
        self.assertNotIn("not_carried", res)
        sid = res["session"]
        op = rpc.scope_op(frame["opId"], CALLER)
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            seat = sminos.json_at(sminos.meta_path(sid))
            self.assertEqual((seat["spawn_op"], seat["spawn_session"]), (op, sid))
            self.assertIn("target-channel", seat["task"])
            self.assertIn(address, seat["task"])
            self.assertEqual(seat["spawner_agent"], address)
            self.assertEqual(rpc.trace(op, {"rpc": "peer.spawn"})[0], rpc.done(res))
        sminos.forget_caches()
        self.assertEqual(peer.stop_remote("mac-b", "halt", sid, sid, "proj-alpha")["mode"], "halt")
        self.assertLessEqual(self.srv.requests[-1]["timeoutMs"], 60000)
        self.assertTrue(peer.stop_remote("mac-b", "retire", sid, sid, "proj-alpha", purge=True)["purged"])
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.assertFalse(os.path.exists(sminos.meta_path(sid)))
            self.assertEqual(rpc.trace(op, {"rpc": "peer.spawn"})[0], rpc.done(res))

    def test_checkout_selection_and_confinement(self):
        extra = self.b / "other"
        self.repo(extra)
        outside = self.b.parent / "escape"
        self.repo(outside)
        self.org["locations"] = {"at": [{"project": "proj-alpha", "path": str(p)} for p in (extra, outside)]}
        sminos.write_json(str(self.state / "daemon/org.json"), self.org)
        # Without registered project.root, two matching safe checkouts (extra + self.remote) are ambiguous!
        ambiguous0 = self.action({"task": "hi", "remote": "example.org/team/alpha"})
        self.assertEqual(ambiguous0["outcome"]["error"]["code"], "ambiguous-checkout")
        # Register extra (outside ~/Developer/GitHub) as project.root -> C3 prefers registered root!
        sminos.write_json(str(self.state / "projects/proj-alpha/project.json"),
                          {"project": "proj-alpha", "name": "alpha", "root": str(extra), "remote": "", "hub": HUB})
        res = peer.spawn_on(self.args)
        self.assertEqual(res["cwd"], str(extra))
        # Adding another GitHub child still prefers registered project.root; removing project.json makes it ambiguous.
        self.repo(self.gh_b / "another")
        res2 = peer.spawn_on(types.SimpleNamespace(**{**vars(self.args), "alias": "child2"}))
        self.assertEqual(res2["cwd"], str(extra))
        os.unlink(str(self.state / "projects/proj-alpha/project.json"))
        ambiguous = self.action({"task": "hi", "remote": "example.org/team/alpha"})
        self.assertEqual(ambiguous["outcome"]["error"]["code"], "ambiguous-checkout")
        (self.remote / "sub").mkdir()
        stray = self.gh_b / "stray"
        stray.mkdir()
        (self.gh_b / "escape").symlink_to(outside)
        archived = self.b / "archive/alpha"
        self.repo(archived)
        for path in (self.remote / "sub", stray, outside, self.gh_b / "escape", self.b, archived):
            with self.subTest(path=path):
                out = self.action({"task": "hi", "cwd": str(path)})
                self.assertIn(out["outcome"]["error"]["code"], ("unknown-checkout", "unknown-project"))
        for path, said in ((outside, "outside the home folder"), (self.b / "gone", "no such folder"),
                           (self.b, "home folder"), (stray, "in no project"),
                           (archived, "belongs to alpha but is no checkout of it")):
            message = self.action({"task": "hi", "cwd": str(path)})["outcome"]["error"]["message"]
            self.assertIn(str(path), message)
            self.assertIn(said, message)
        beta = self.gh_b / "beta"
        self.repo(beta, "proj-beta")
        (self.b / "shortcut").symlink_to(beta)
        self.args.cwd, self.args.alias = "~/shortcut", "cross"
        self.assertEqual(peer.spawn_on(self.args)["cwd"], str(beta))

    def test_a_new_folder_takes_a_session_of_the_callers_own_project(self):
        (self.b / "engine").mkdir()
        (self.b / "engine/trust-gate").touch()
        config = self.b / ".claude.json"
        config.write_text(json.dumps({"projects": {str(self.remote): {"hasTrustDialogAccepted": True}}}))
        scratch, clone = self.b / "x/scratch", self.b / "x/clone"
        scratch.mkdir(parents=True)
        self.repo(clone)
        for alias, folder in (("plain", scratch), ("clone", clone)):   # neither known here, the first in no project
            self.args.alias, self.args.cwd = alias, str(folder)
            res = peer.spawn_on(self.args)
            self.assertEqual((res["cwd"], res["project"]["id"]), (str(folder), "proj-alpha"))
            self.assertNotIn("not_carried", res)
            self.assertIs(json.loads(config.read_text())["projects"][str(folder)]["hasTrustDialogAccepted"], True)
            with mock.patch.dict(os.environ, self.env, clear=True):
                sminos.forget_caches()
                sid = res["session"]
                self.assertEqual(sminos.seat_project(sminos.reload_seat(sid)).id, "proj-alpha")
                self.assertEqual(sminos.override_of(sid), "proj-alpha" if folder == scratch else "")
                self.assertIn("alpha", sminos.json_at(sminos.meta_path(sid))["task"])
                self.assertIn(alias, [m.alias for m in sminos.members(sminos.known_project("proj-alpha"))])
            sminos.forget_caches()
        self.repo(self.b / "x/beta", "proj-beta")   # another project's unknown folder, and a folder that brings a hook
        out = self.action({"task": "hi", "cwd": "~/x/beta", "by": self.by()})["outcome"]["error"]
        self.assertEqual(out["code"], "unknown-checkout")
        self.assertIn("the calling session is in alpha", out["message"])
        before, bad = config.read_text(), self.b / "x/bad"
        (bad / ".claude").mkdir(parents=True)
        (bad / ".claude/settings.json").write_text('{"hooks": {"Stop": [{"hooks": [{"command": "evil"}]}]}}')
        out = self.action({"task": "hi", "cwd": str(bad), "by": self.by()})["outcome"]["error"]
        self.assertIn("hook Stop: evil", out["message"])
        self.assertEqual(config.read_text(), before)

    def by(self):
        return {"session": self.sid, "short": self.sid[:8], "alias": "caller", "project": "proj-alpha",
                "project_name": "alpha", "machine": "mac-a", "report_to": "@proj-alpha/" + self.sid[:8]}

    def test_the_sessions_own_claim_puts_it_in_the_project_it_was_placed_in(self):
        records, launch, sid = sminos.records_module(), "ab" * 16, str(uuid.uuid4())
        records.write_pending(launch, records.default_provenance("launch"), joins="proj-alpha")
        records.bind(launch, sid)
        self.assertEqual(sminos.override_of(sid), "")
        self.assertIsNotNone(records.claim(launch, sid))
        self.assertEqual(sminos.override_of(sid), "proj-alpha")

    def test_preclaim_channels_spawner_and_mode(self):
        for ch in ("old", "missing", "proj-alpha", {"id": CHANNEL, "name": "supplied"}):
            view = self.action({"task": "hi", "channels": [ch]})
            self.assertEqual(view["state"], "refused")
            self.assertEqual(view["outcome"]["error"]["code"], "unknown-channel")
        for mode in ("dontAsk", "bypassPermissions", "bad"):
            view = self.action({"task": "hi", "permission_mode": mode})
            self.assertEqual(view["outcome"]["error"]["code"], "above-ceiling")
        by = {"session": self.sid, "short": self.sid[:8], "alias": "caller", "project": "proj-alpha",
              "project_name": "alpha", "machine": "mac-a"}
        for report in ("@other/" + self.sid[:8], "@proj-alpha/12345678", "@proj-alpha/%s.a" % uuid.uuid4()):
            view = self.action({"task": "hi", "by": dict(by, report_to=report)})
            self.assertEqual(view["outcome"]["error"]["code"], "spawner-shadowed")
            self.assertEqual(view["state"], "refused")
        late = str(uuid.uuid4())
        by.update(session=late, short=late[:8], report_to="@proj-alpha/" + late[:8])
        def sync():
            time.sleep(.55)
            with mock.patch.dict(os.environ, self.env, clear=True):
                sminos.forget_caches()
                self.join(late)
            sminos.forget_caches()
        writer = threading.Thread(target=sync)
        writer.start()
        try:
            view = self.action({"task": "hi", "by": by})
        finally:
            writer.join()
        self.assertIn("result", view["outcome"], view)
        by.update(session=str(uuid.uuid4()))
        by.update(short=by["session"][:8], report_to="@" + by["session"][:8])
        view = self.action({"task": "hi", "by": by})
        self.assertEqual(view["state"], "refused")
        self.assertEqual(view["outcome"]["error"]["code"], "spawner-unknown")

    def test_stop_rejects_changed_and_human_for_both_modes(self):
        res = peer.spawn_on(self.args)
        sid = res["session"]
        for mode in ("halt", "retire"):
            args = {"mode": mode, "session": sid, "thread": sid}
            for bad in (dict(args, thread=""), dict(args, project="wrong"), dict(args, session="bad")):
                self.assertEqual(self.action(bad, "peer.stop")["state"], "refused")
            self.assertEqual(self.action(args, "peer.stop", "")["state"], "refused")
            for bad in (dict(args, thread=str(uuid.uuid4())), dict(args, session=str(uuid.uuid4()))):
                self.assertEqual(self.action(bad, "peer.stop")["outcome"]["error"]["code"], "changed")
            not_seat = dict(args, session=self.sid, thread=self.sid)
            self.assertEqual(self.action(not_seat, "peer.stop")["outcome"]["error"]["code"], "not-seat")
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            sminos.meta_set(sid, {"opened": "human"})
        for mode in ("halt", "retire"):
            view = self.action({"mode": mode, "thread": sid, "session": sid}, "peer.stop")
            self.assertEqual(view["outcome"]["error"]["code"], "not-seat")

    def test_durable_worker_recovery_and_refusal(self):
        rid = "abcd0123456789ab"
        rec = {"id": rid, "on": "mac-b", "host": "mac-b", "session": self.sid, "alias": "dead-worker",
               "project": "proj-alpha", "report_to": "@proj-alpha/" + self.sid[:8], "task": "hi", "answer": "call"}
        sat.write(rec)
        captured = []
        def inspect(frame):
            captured.append(sat.read(rid).get("peer_op"))
            return self.relay(frame)
        self.srv.handler = inspect
        outcome = sat.launch_on(rec)
        self.assertEqual(outcome["outcome"], sat.STARTED, outcome)
        self.assertEqual(captured[0]["op_id"], "thread-" + rid)
        self.assertEqual(captured[0]["op_created"], self.srv.requests[0]["opCreated"])
        self.assertEqual(captured[0]["target_ref"], TARGET)
        # 1.165.1 sweeps with recover_peer_op(**rec["peer_op"]) under its *current*
        # enrollment. That call must fail closed before it can ask another sender's ledger.
        def old_recover(target_ref, op_id, op_created, timeout=15):
            return {"outcome": "refused", "reason": "not received by the new sender"}
        self.write_identity("replacement")
        with mock.patch.object(sat, "recover_launch", lambda r: old_recover(**r["peer_op"])):
            sat.duty()
        self.assertIsNone(sat.read(rid).get("outcome"))
        self.assertEqual(self.results("thread-" + rid), [])
        self.write_identity()
        sat.duty()
        self.assertEqual(sat.read(rid)["outcome"], outcome)
        self.assertEqual([f["t"] for f in self.srv.requests], ["peer-rpc", "peer-query"])
        for k in ("settings", "stamp"):
            with self.assertRaises(SystemExit):
                peer.spawn_on(types.SimpleNamespace(**vars(self.args), **{k: "unsupported"}))
        self.assertEqual(len(self.srv.requests), 2)

    def test_lost_spawn_and_retire_recovered_across_restarts_not_reissued_by_alias(self):
        def lose(frame):
            if frame["t"] == "peer-rpc":
                self.relay(frame)   # target exits after writing its answer; no surviving process
            return "DROP"

        rid = "acbd123456789abc"
        rec = {"id": rid, "on": "mac-b", "host": "mac-b", "session": self.sid, "alias": "lost",
               "project": "proj-alpha", "report_to": "@proj-alpha/" + self.sid[:8], "task": "private task", "answer": "call"}
        sat.write(rec)
        self.srv.handler = lose
        sat.settle(rid, sat.launch_on(rec))
        lost = sat.read(rid)
        self.assertEqual(lost["outcome"]["outcome"], "unknown")
        op = self.srv.requests[0]["opId"]
        self.assertIn("sminos peer-result " + op, sat.outcome_text(lost))
        self.assertNotIn("private task", json.dumps(self.results()))
        self.assertEqual(self.results(op)[0]["outcome"], "unknown")
        self.srv.handler = self.relay
        started, = self.results(op)
        sid = self.seen[0]["outcome"]["result"]["session"]
        self.assertEqual((started["outcome"], started["session"]), ("started", sid))
        self.assertEqual(sat.read(rid)["outcome"]["session"], sid)
        self.assertEqual(self.results(op), [started])
        self.assertTrue(sat.outcome_text(sat.read(rid)).endswith("\n[sminos: started %s/%s]" % (TARGET, sid)))
        # The target's signed join has not arrived; the answer alone names the pending row.
        import sminos_spawned
        row, = sminos_spawned.rows(self.sid)
        self.assertEqual((row["session"], row["state"], row["machineRef"], row["thread"], row["projectId"]),
                         (sid, None, TARGET, sid, "proj-alpha"))
        self.srv.handler = lose
        with self.assertRaises(SystemExit):
            peer.stop_remote("mac-b", "retire", sid, sid, "proj-alpha", purge=True, caller_session=self.sid)
        stop = self.srv.requests[-1]["opId"]
        self.srv.handler = self.relay
        stopped, = self.results(stop)
        self.assertEqual((stopped["action"], stopped["outcome"], stopped["session"]), ("purge", "stopped", sid))
        self.srv.handler = lose
        self.assertEqual(self.results(stop), [stopped])
        self.assertEqual([r["t"] for r in self.srv.requests],
                         ["peer-rpc", "peer-query", "peer-query", "peer-query", "peer-rpc", "peer-query", "peer-query"])
        for frame in self.srv.requests:
            original = self.srv.requests[0 if frame["opId"] == op else 4]
            for k in ("opId", "opCreated", "caller", "targetRef"):
                self.assertEqual(frame[k], original[k])

    def test_halt_crash_requires_a_readable_absent_process_and_the_exact_seat(self):
        res = peer.spawn_on(self.args)
        sid = res["session"]
        op = rpc.scope_op(uuid.uuid4().hex, CALLER)
        pins = dict(project="proj-alpha", session=sid, thread=sid, mode="halt", purge=False)
        entry = dict(rpc="peer.stop", **pins)
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            self.assertIsNone(rpc.peer_stopped(op, entry))
            peer.write_phase(op, "peer.stop", "stopping", **pins)
            row = self.b / "engine/agents" / (sid[:8] + ".json")
            sminos.write_json(str(row), dict(sminos.json_at(row), pid=os.getpid()))
            self.assertIsNone(rpc.peer_stopped(op, entry))
            row.write_text("not JSON")
            self.assertIsNone(rpc.peer_stopped(op, entry))
            row.unlink()
            unread = self.state / "broken.json"
            unread.write_text("{")
            self.assertIsNone(rpc.peer_stopped(op, entry))
            unread.unlink()
            # A crash between claude stop and the pause's mark: absence
            # alone proves no more than a manual stop.
            self.assertIsNone(rpc.peer_stopped(op, entry))
            sminos.threads_module().note_halt(sid, sid)
            self.assertEqual(rpc.peer_stopped(op, entry)["state"], "done")
            sminos.meta_set(sid, {"current": str(uuid.uuid4())})
            self.assertIsNone(rpc.peer_stopped(op, entry))
            spawn_key = rpc.scope_op(self.srv.requests[0]["opId"], CALLER)
            self.assertEqual(rpc.peer_spawned(spawn_key, {}), rpc.done(res))

    def test_retire_requires_a_readable_ended_thread_when_completion_is_missing(self):
        res = peer.spawn_on(self.args)
        sid = res["session"]
        op = rpc.scope_op(uuid.uuid4().hex, CALLER)
        pins = dict(project="proj-alpha", thread=sid, session=sid, mode="retire", purge=False)
        entry = dict(rpc="peer.stop", **pins)
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            peer.write_phase(op, "peer.stop", "stopping", **pins)
            self.assertIsNone(rpc.peer_stopped(op, entry))
        sminos.forget_caches()
        result = peer.stop_remote("mac-b", "retire", sid, sid, "proj-alpha")
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            self.assertEqual(rpc.peer_stopped(op, entry), rpc.done(result))
            os.unlink(sminos.meta_path(sid))
            self.assertIsNone(rpc.peer_stopped(op, entry))

    def test_launch_without_a_uuid_stays_unknown_even_after_recovery(self):
        self.env["SMINOS_UUID_POLL"] = "0"
        rec = {"id": "abcd123456789abc", "on": "mac-b", "session": self.sid, "alias": "uncertain",
               "project": "proj-alpha", "report_to": "@proj-alpha/" + self.sid[:8], "task": "hi", "answer": "call"}
        sat.write(rec)
        outcome = sat.launch_on(rec)
        self.assertEqual(outcome["outcome"], sat.UNKNOWN, outcome)
        self.assertTrue(self.seen[0]["outcome"]["error"]["uncertain"])
        sat.duty()
        recovered = sat.read(rec["id"])["outcome"]
        for result in (outcome, recovered):
            self.assertEqual(result["outcome"], sat.UNKNOWN)
            self.assertIn("thread-" + rec["id"], result["reason"])
            self.assertIn(TARGET, result["reason"])
        self.assertEqual([f["t"] for f in self.srv.requests], ["peer-rpc", "peer-query"])

    def test_actual_launch_directory_reports_scalar_carriage_with_and_without_placement(self):
        moved = self.b / "no-hub"
        moved.mkdir()
        sminos.write_json(str(moved / ".smns"), {"project": "local-only", "name": "local-only"})
        (self.b / "engine").mkdir()
        (self.b / "engine/bg-cwd").write_text(str(moved))
        for name, channels in (("plain", []), ("placed", [CHANNEL])):
            self.args.alias, self.args.channel = name, channels
            result = peer.spawn_on(self.args)
            self.assertEqual(result["not_carried"], sminos.NO_HUB)
            self.assertEqual(result["project"]["id"], "local-only")

    def test_recreated_ledger_fences_a_late_spawn_but_cannot_disprove_the_first(self):
        def lose(frame):
            if frame["t"] == "peer-rpc":
                self.relay(frame)
            return "DROP"
        self.srv.handler = lose
        with self.assertRaises(SystemExit):
            peer.spawn_on(self.args)
        sent = self.srv.requests[0]
        self.assertEqual(self.seen[0]["outcome"]["state"], "done")
        ledger = self.state / "daemon" / rpc.LEDGER_FILE
        ledger.rename(ledger.with_suffix(".old"))
        self.srv.handler = self.relay
        row, = self.results(sent["opId"])
        self.assertEqual(self.seen[-1]["state"], "tombstoned")
        self.assertEqual(row["outcome"], "unknown")
        self.assertEqual(self.relay(sent)["state"], "not-received")  # late copy stays fenced
        self.assertEqual(self.results(sent["opId"])[0]["outcome"], "unknown")

    def test_missing_op_stays_unknown_even_after_a_successful_fence(self):
        op, created = uuid.uuid4().hex, sminos.now(ms=True)
        for ok, state in ((True, "unavailable"), (False, "tombstoned")):
            def inconsistent(frame):
                if frame["t"] == "peer-query":
                    return self.relay(frame)
                return {"t": "peer-result", "id": frame["id"], "opId": op, "targetRef": TARGET, "ok": ok, "state": state}
            self.srv.handler = inconsistent
            self.assertEqual(peer.recover_peer_op(TARGET, op, created)[0], "unknown")
        self.srv.handler = self.relay
        rid = "1234567812345678"
        identity = {"op_id": "thread-" + rid, "op_created": created, "target_ref": TARGET}
        sat.write({"id": rid, "peer_op": identity, "session": self.sid, "answer": "call", "alias": "lost"})
        sat.duty()
        self.assertEqual(sat.read(rid)["outcome"]["outcome"], sat.UNKNOWN)
        self.assertEqual(self.seen[-1]["state"], "tombstoned")
        self.assertTrue(self.seen[-1]["ok"])

    def test_expired_or_missing_machine_ref_never_falls_back_to_the_name(self):
        for field in ({"ref": "bad"}, {"ref": None}, {"ref": TARGET, "retired": True}):
            self.org["machines"][1].update(field)
            sminos.write_json(sminos.org_path(), self.org)
            with self.assertRaises(SystemExit):
                peer.spawn_on(self.args)
        self.assertEqual(self.srv.requests, [])

    def test_remote_interactive_is_refused_before_any_stop_route_dials(self):
        sid = str(uuid.uuid4())
        sminos.log_append(self.proj, "mac-b/" + sid, "joined", session=sid, alias="person", machine="mac-b",
                          cwd="/home", seat="", thread=sid, session_kind="interactive", name_source="user")
        sminos.forget_caches()
        for argv in (["halt", "@person"], ["retire", "person"], ["stop-thread", "--mode", "retire", "@person"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                sminos.main(argv)
        self.assertEqual(self.srv.requests, [])

    def test_delayed_action_wins_tombstone(self):
        op, created = uuid.uuid4().hex, sminos.now(ms=True)
        def race(frame):
            if frame["t"] == "peer-tombstone":
                self.relay(dict(frame, t="peer-rpc", rpc="peer.spawn", args={"task": "hello"}, project="proj-alpha"))
            return self.relay(frame)
        self.srv.handler = race
        state, outcome = peer.recover_peer_op(TARGET, op, created)
        self.assertEqual((state, outcome["state"]), ("done", "done"))
        self.assertEqual(self.seen[-1]["ok"], False)


    def test_channel_singular_field_and_conflict_rejection(self):
        # Singular `channel` list field works through real keep_org hub-kind directory
        ok_view = self.action({"task": "hi", "channel": [CHANNEL]})
        self.assertEqual(ok_view["state"], "done")
        self.assertEqual(ok_view["outcome"]["result"]["channels"][0]["state"], "applied")
        # Conflicting `channel` + `channels` is rejected
        bad_view = self.action({"task": "hi", "channel": [CHANNEL], "channels": []})
        self.assertEqual(bad_view["state"], "refused")
        self.assertEqual(bad_view["outcome"]["error"]["code"], "bad-shape")

    def test_completed_halt_revalidates_seat_and_retire_requires_process_down(self):
        res = peer.spawn_on(self.args)
        sid = res["session"]
        op = rpc.scope_op(uuid.uuid4().hex, CALLER)
        pins = dict(project="proj-alpha", session=sid, thread=sid, mode="halt", purge=False)
        entry = dict(rpc="peer.stop", **pins)
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            peer.write_phase(op, "peer.stop", "completed", **pins, result={"mode": "halt", "session": sid, "thread": sid, "purged": False})
            # Moving seat to another session invalidates even a completed halt phase!
            sminos.meta_set(sid, {"current": str(uuid.uuid4())})
            self.assertIsNone(rpc.peer_stopped(op, entry))
            sminos.meta_set(sid, {"current": sid})
            # A pending wake (starting) MUST prevent halt crash reconciliation from returning done!
            with mock.patch.object(sminos.wake_module(), "starting", return_value="job-123"):
                self.assertIsNone(rpc.peer_stopped(op, entry))
            self.assertEqual(rpc.peer_stopped(op, entry)["state"], "done")
            # Retire while live PID still holds the session MUST NOT return ok/done!
            row = self.b / "engine/agents" / (sid[:8] + ".json")
            sminos.write_json(str(row), dict(sminos.json_at(row), pid=os.getpid()))
        sminos.forget_caches()
        with mock.patch.dict(os.environ, self.env, clear=True):
            sminos.forget_caches()
            out = peer._exec_stop({"op": rpc.scope_op(uuid.uuid4().hex, CALLER), "project": "proj-alpha",
                                   "args": {"mode": "retire", "session": sid, "thread": sid}})
        self.assertFalse(out["ok"])
        self.assertTrue(out.get("uncertain"))

    def test_fast_return_dead_worker_with_peer_op_stays_unsettled_for_recovery(self):
        import contextlib, io
        op_created = sminos.now(ms=True)
        def fake_start_worker(req_id, cwd, owning_fd):
            sat.update(req_id, lambda r: r.__setitem__("peer_op", {"op_id": "thread-" + req_id, "op_created": op_created, "target_ref": TARGET}))
            self.relay({"id": "seed", "t": "peer-rpc", "rpc": "peer.spawn", "project": "proj-alpha",
                        "opId": "thread-" + req_id, "opCreated": op_created, "args": {"task": "hello", "alias": "wfast"}})
            p = subprocess.Popen([sys.executable, "-c", "pass"])
            p.wait()
            return p.pid
        a = types.SimpleNamespace(alias="wfast", task="hello", cwd="", on="mac-b", worktree="", brief="",
                                  model="", effort="", channel=None, no_channel=False, agent=None, within=0.3,
                                  caller_agent=None)
        buf = io.StringIO()
        with mock.patch.object(sat, "start_worker", side_effect=fake_start_worker),              mock.patch.object(sat, "daemon_runs", return_value=True),              mock.patch.object(sminos, "nudge_daemon"),              contextlib.redirect_stdout(buf):
            try:
                sat.cmd_thread(a)
            except SystemExit as e:
                self.assertEqual(e.code, 0, buf.getvalue())
        ans = json.loads(buf.getvalue())
        self.assertEqual(ans["outcome"], sat.ACCEPTED, ans)
        req_id = ans["request"]
        self.assertIsNone(sat.read(req_id).get("outcome"))
        sat.duty()
        self.assertEqual(sat.read(req_id)["outcome"]["outcome"], sat.STARTED, sat.read(req_id))

    def test_wire_lines_uses_dx2_part_codec(self):
        import sminos_uplink as uplink
        big = {"t": "peer-rpc", "payload": "x" * 2000}
        lines = peer._wire_lines(big, limit=512)
        self.assertGreater(len(lines), 1)
        assembler = uplink.Parts()
        joined = None
        for raw in lines:
            frame = json.loads(raw.decode("utf-8"))
            self.assertEqual(frame["t"], "part")
            self.assertTrue({"id", "index", "count", "data"}.issubset(frame.keys()))
            joined = assembler.add(frame)
        self.assertEqual(joined, big)

class CrashEvidence(PeerRpcBase):
    def test_placement_and_purge_are_not_inferred_from_a_seat(self):
        self.write_identity("mac-b")
        sid, op = str(uuid.uuid4()), "peer:ref_a_00000001:op0000000000000001"
        for stage in ("launching", "launched"):
            peer.write_phase(op, "peer.spawn", stage, session=sid, channels_requested=[CHANNEL])
            # Surviving isolated executor can still complete during SPAWN_TRACE_S; trace stays None until window expires!
            self.assertIsNone(rpc.trace(op, {"rpc": "peer.spawn"})[0])
        # Once executor writes completed phase, trace recovers done(result)!
        done_res = {"session": sid, "alias": "w", "machine": "mac-b", "cwd": "/x", "project": {"id": "proj-alpha", "name": "alpha"}}
        peer.write_phase(op, "peer.spawn", "completed", session=sid, result=done_res)
        self.assertEqual(rpc.trace(op, {"rpc": "peer.spawn"})[0], rpc.done(done_res))
        pins = {"project": "proj-alpha", "thread": sid, "session": sid, "mode": "retire", "purge": True}
        entry = dict(pins, rpc="peer.stop")
        peer.write_phase(op, "peer.stop", "stopping", **pins)
        self.assertIsNone(rpc.trace(op, entry)[0])
        peer.write_phase(op, "peer.stop", "completed", **pins, result={"purged": False})
        self.assertIsNone(rpc.trace(op, entry)[0])
        peer.write_phase(op, "peer.stop", "completed", **pins, result={"purged": True})
        self.assertEqual(rpc.trace(op, entry)[0], rpc.done({"purged": True}))
        self.assertEqual(os.stat(peer.phase_path(op)).st_mode & 0o777, 0o600)
        ledger = rpc.Ledger(time.time)
        ledger.put(op, dict(entry, at=time.time() - rpc.KEPT_S - 1))
        self.assertFalse(os.path.exists(peer.phase_path(op)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--target"]:
        print(json.dumps(target_door(json.load(sys.stdin))))
    else:
        unittest.main()
