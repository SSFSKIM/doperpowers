#!/usr/bin/env python3
"""sminos under its endpoint (RL10, O12 M5): discovery of rl10.json, the
hello and its welcome, the cutover's identity (daemon/identity.json, a rename
the endpoint made included), the revocation set (daemon/revoked.json), the
endpoint's policy as the machine's, and the DX1 key's handover — the uplink
run in this process (`sminos_uplink.run_rl10`) against sminos's own endpoint
stand-in (endpoint_standin.py), in process too.

What a whole `daemon run` does with it (the supervisor's switch, `daemon
status`, no connection to the hub) is test-uplink.sh's RL10 section; the hub
verbs on a cut-over machine are test-hub.sh's.

Hermetic: every test has its own HOME, SMINOS_HOME and MAWS_USER_DATA under
one temporary directory; nothing listens beyond a Unix socket there.
Run: python3 -B sminos/tests/test_rl10.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import base64
import glob
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
BASE = tempfile.mkdtemp(prefix="smr.", dir="/tmp")   # short: a Unix socket's path is bounded
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "DAEMON_HOST",
            "MAWS_LANE", "SMNS_MEMBER", "XDG_CONFIG_HOME"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0")
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import endpoint_standin  # noqa: E402
import sminos  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_daemon as daemon  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_marker as marker  # noqa: E402
import sminos_outcomes as outcomes  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_records as records  # noqa: E402
import sminos_requests as requests  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_rpc as rpc  # noqa: E402
import sminos_threads as threads  # noqa: E402
import sminos_uplink as uplink  # noqa: E402
import fed_link  # noqa: E402 — a Link on the projection (a standalone feed)

KEY = base64.urlsafe_b64encode(bytes(range(32))).rstrip(b"=").decode()
S1 = "6c000001-0000-4000-8000-0000000000c1"
S2 = "6c000002-0000-4000-8000-0000000000c2"
S3 = "6c000003-0000-4000-8000-0000000000c3"
S0 = "6c000000-0000-4000-8000-0000000000c0"


def wait_for(pred, timeout=30, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = pred()
        if got:
            return got
        time.sleep(step)
    return pred()


def daemon_log():
    try:
        with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
            return f.read()
    except OSError:
        return ""


def read(path):
    with open(path) as f:
        return json.load(f)


class Machine(unittest.TestCase):
    """A fresh installation per test: its HOME, SMINOS_HOME and the
    endpoint's directory under MAWS_USER_DATA."""

    def setUp(self):
        home = tempfile.mkdtemp(dir=BASE)
        os.environ.update(HOME=os.path.join(home, "h"), SMINOS_HOME=os.path.join(home, "s"),
                          MAWS_USER_DATA=os.path.join(home, "m"))
        os.environ.pop("SMINOS_RL10", None)
        os.environ.pop("DAEMON_HOST", None)
        for d in (os.environ["HOME"] + "/.claude/sessions", os.environ["SMINOS_HOME"] + "/daemon"):
            os.makedirs(d, mode=0o700)
        self.epdir = os.path.join(os.environ["MAWS_USER_DATA"], "mawsd", "endpoint")
        sminos.forget_caches()
        rl10._SAID.update(find=None, revoked=None)

    def hub_json(self, machine="testhost", org="org-1", former=None):
        """The machine before its first welcome: named `machine`
        (DAEMON_HOST), hub.json left as `hub enroll` wrote it, whose org and
        key `legacy-key?` reads and which enrolls nothing."""
        os.environ["DAEMON_HOST"] = machine
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", "hub.json")
        sminos.write_json(path, {"hub": "http://127.0.0.1:9", "org": org, "machine": machine, "client_id": "c",
                                 "client_secret": "s", "key": KEY, "former": former or {},
                                 "enrolled": "2026-10-01T00:00:00Z"}, mode=0o600)
        sminos.forget_caches()

    def endpoint(self, **fields):
        ep = endpoint_standin.Endpoint(self.epdir, **fields)
        ep.start()
        self.addCleanup(ep.stop)
        return ep

    def uplink(self):
        """`sminos daemon uplink`'s RL10 loop, in this process, until the test ends."""
        halt, box = threading.Event(), {}
        thread = threading.Thread(target=lambda: box.update(kept=uplink.run_rl10(halt.is_set, halt)), daemon=True)
        thread.start()

        def stop():
            halt.set()
            for wake in list(uplink.WAKES):   # as what sets it in the product does: a quiet loop sleeps on
                wake()
            thread.join(30)
            if box.get("kept") is not None:
                box["kept"].close()
        self.addCleanup(stop)
        return stop

    def identity(self):
        path = rl10.identity_path()
        return read(path) if os.path.exists(path) else None


# ------------------------------------------------------------- discovery


class Discovery(Machine):
    def write(self, mode=0o600, **override):
        os.makedirs(self.epdir, exist_ok=True)
        d = {"socket": os.path.join(self.epdir, "rl10.sock"), "pid": 1, "build": "b", "token": "ab" * 32,
             "protocol": 1, **override}
        path = os.path.join(self.epdir, "rl10.json")
        with open(path, "w") as f:
            json.dump(d, f)
        os.chmod(path, mode)
        return path

    def test_where_the_file_is(self):
        self.assertEqual(rl10.path(), os.path.join(os.environ["MAWS_USER_DATA"], "mawsd", "endpoint", "rl10.json"))
        os.environ["SMINOS_RL10"] = "/elsewhere/rl10.json"
        self.assertEqual(rl10.path(), "/elsewhere/rl10.json", "SMINOS_RL10 names it for a test")
        del os.environ["SMINOS_RL10"]
        del os.environ["MAWS_USER_DATA"]
        home = os.environ["HOME"]
        with mock.patch.object(rl10.sys, "platform", "darwin"):
            self.assertEqual(rl10.path(), home + "/Library/Application Support/MAWS/mawsd/endpoint/rl10.json")
        with mock.patch.object(rl10.sys, "platform", "linux"):
            self.assertEqual(rl10.path(), home + "/.config/MAWS/mawsd/endpoint/rl10.json")
            with mock.patch.dict(os.environ, XDG_CONFIG_HOME="/x"):
                self.assertEqual(rl10.path(), "/x/MAWS/mawsd/endpoint/rl10.json")

    def test_no_file_is_no_endpoint_and_says_nothing(self):
        self.assertIsNone(rl10.find())
        self.assertNotIn("rl10:", daemon_log())

    def test_a_good_file(self):
        self.write()
        info = rl10.find()
        self.assertEqual((info["socket"], info["token"], info["protocol"]),
                         (os.path.join(self.epdir, "rl10.sock"), "ab" * 32, 1))

    def test_what_is_no_endpoint_is_said_once(self):
        other_uid = os.getuid() + 1
        cases = [
            ("mode 644", lambda: self.write(0o644), "is mode 644, not 600"),
            ("another uid", lambda: self.write(), "not this one (%d)" % other_uid),
            ("protocol 2", lambda: self.write(protocol=2), "speaks protocol 2, not 1"),
            ("a short token", lambda: self.write(token="ab" * 31), "has no token of 64 hex characters"),
            ("no socket", lambda: self.write(socket=""), "names no socket"),
        ]
        for label, make, words in cases:
            with self.subTest(label):
                make()
                patch = mock.patch.object(rl10.os, "getuid", return_value=other_uid) if label == "another uid" \
                    else mock.patch.object(rl10, "PROTOCOL", rl10.PROTOCOL)
                with patch:
                    self.assertIsNone(rl10.find())
                    self.assertIsNone(rl10.find())
                self.assertEqual(daemon_log().count(words), 1, "%s: said once" % label)
                self.assertNotIn("ab" * 31, daemon_log(), "the token is never written")

    def test_a_link_is_no_endpoint(self):
        target = self.write()
        os.rename(target, target + ".real")
        os.symlink(target + ".real", target)
        self.assertIsNone(rl10.find())
        self.assertIn("cannot be opened", daemon_log())


# ------------------------------------------------------------- the hello, the welcome, the identity


class Welcome(Machine):
    def test_a_wrong_token_is_closed_and_backed_off_and_cuts_nothing_over(self):
        self.hub_json()
        ep = self.endpoint()
        ep.token = "cd" * 32   # rl10.json still names the old one
        self.uplink()
        self.assertTrue(wait_for(lambda: len(ep.refused) >= 2, 10), "dialled again after its backoff")
        time.sleep(1.2)
        self.assertLessEqual(len(ep.refused), 3, "backing off: 1 s, then 2 s")
        self.assertEqual(ep.hellos, [])
        self.assertIsNone(self.identity(), "no identity.json is written")
        self.assertFalse(rl10.cut_over())
        self.assertIn("the endpoint did not welcome this machine: the endpoint closed the socket", daemon_log())

    def test_a_refuse_is_said(self):
        ep = self.endpoint(refuse_reason="token")
        ep.token = "cd" * 32
        self.uplink()
        wait_for(lambda: "refused the hello: token" in daemon_log(), 10)
        self.assertIn("the endpoint refused the hello: token", daemon_log())

    def test_a_welcome_without_the_whole_identity_cuts_nothing_over(self):
        self.hub_json()
        ep = self.endpoint()
        ep.identity = {k: v for k, v in ep.identity.items() if k not in ("org", "ref")}
        self.uplink()
        self.assertTrue(wait_for(lambda: len(ep.hellos) >= 2, 10), "dialled again after its backoff")
        self.assertIsNone(self.identity(), "no identity.json is written")
        self.assertFalse(rl10.cut_over())
        self.assertIn("a welcome whose identity has no org, ref: the endpoint is not enrolled", daemon_log())
        self.assertEqual([f["t"] for f in ep.frames()], ["hello"] * len(ep.hellos), "nothing but the hello goes up")

    def test_a_welcome_naming_a_machine_with_a_newline_after_it_is_refused(self):
        # The name becomes the machine's writer and its directories' names.
        ident = {"org": "org-1", "hub": "h", "name": "newname", "former": ["oldname"], "ref": "r",
                 "enrolled": "2026-10-27T00:00:00.000Z"}
        self.assertEqual(rl10.welcome_identity({"protocol": rl10.PROTOCOL, "identity": ident})["name"], "newname")
        for bad in ({"name": "newname\n"}, {"former": ["oldname\n"]}):
            with self.assertRaises(ValueError, msg=bad):
                rl10.welcome_identity({"protocol": rl10.PROTOCOL, "identity": {**ident, **bad}})

    def probe(self):
        return subprocess.run([sys.executable, str(SCRIPTS / "sminos.py"), "daemon", "probe"], capture_output=True,
                              text=True, timeout=60)

    def test_the_probe_cuts_over_only_on_a_whole_welcome(self):
        self.hub_json()
        out = self.probe()
        self.assertEqual((out.returncode, out.stdout.split(":")[0]), (1, "no endpoint"))
        ep = self.endpoint()
        ep.identity = {**ep.identity, "enrolled": ""}
        out = self.probe()
        self.assertEqual(out.returncode, 1)
        self.assertIn("present but not enrolled (a welcome whose identity has no enrolled", out.stdout)
        ep.identity, token = {**ep.identity, "enrolled": "2026-10-27T00:00:00.000Z"}, ep.token
        ep.token = "cd" * 32
        out = self.probe()
        self.assertEqual(out.returncode, 1)
        self.assertIn("it did not welcome this machine (the endpoint closed the socket", out.stdout)
        ep.refuse_reason = "not-listed"
        out = self.probe()
        self.assertIn("the endpoint refused the hello: not-listed", out.stdout)
        self.assertIsNone(self.identity(), "nothing cut over yet")
        self.assertEqual([f["t"] for f in ep.frames()], ["hello"], "a probe sends nothing but its hello")
        ep.token, ep.refuse_reason = token, None
        out = self.probe()
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("welcomed as testhost of org org-1: this machine is cut over", out.stdout)
        self.assertEqual(self.identity()["name"], "testhost")

    def test_the_first_welcome_cuts_over(self):
        self.hub_json(former={"older": [S0]})
        ep = self.endpoint(policy={"read_only": False, "ceiling": "default"})
        self.uplink()
        hello = ep.wait(lambda f: f["t"] == "hello")
        self.assertEqual(ep.hellos[0][1], hello, "the hello is the connection's first line")
        self.assertEqual(hello["token"], ep.token)
        self.assertEqual(hello["protocol"], {"major": 1, "minor": 0})
        self.assertEqual(hello["capabilities"], ["audience", "record", "locations", "channels", "peer-rpc", "ledger-name",
                                                 "moved", "sends-entered", "ownership", "ownerships", "send.waking"],
                         "its archive copies only the admitted projection (O18 D9); it executes record.* (MAWS O8 M6b); "
                         "it keeps and acknowledges the org frame's locations (the project registry's §D); "
                         "it sends a thread's declared channels on its member frame (CH1, X5); its RPC ledger has a name; "
                         "a query of a send left `submitted` answers what became of it since; "
                         "it answers what it holds of whose a session is, an ended one's too")
        self.assertEqual(hello["ledger"], read(os.path.join(os.environ["SMINOS_HOME"], "daemon", rpc.LEDGER_FILE))["ledger"],
                         "told once it is on disk")
        self.assertIsInstance(hello["sminos"]["version"], str)
        self.assertEqual(set(hello["policy"]), {"read_only", "ceiling"})
        ident = wait_for(self.identity)
        self.assertEqual(stat.S_IMODE(os.stat(rl10.identity_path()).st_mode), 0o600)
        self.assertEqual({k: ident[k] for k in ("org", "hub", "name", "ref", "enrolled", "build", "former")},
                         {"org": "org-1", "hub": ep.identity["hub"], "name": "testhost", "ref": "machine-ref-1",
                          "enrolled": ep.identity["enrolled"], "build": ep.build, "former": {}},
                         "the welcome's identity; a stray hub.json's former names are no enrollment's, and none is kept")
        self.assertTrue(ident["cutover"])
        sminos.forget_caches()
        self.assertEqual(sminos.enrollment(), {"url": ep.identity["hub"], "org": "org-1", "machine": "testhost"},
                         "enrollment() reads identity.json, not hub.json's hub")
        self.assertEqual(sminos.machine_identity(), ("testhost", {}))
        self.assertFalse(sminos.is_self("older", S0), "a session under a name only hub.json lists is another machine's")
        self.assertEqual(daemon.enrolled_at(), sminos._ts_epoch(ep.identity["enrolled"]))
        self.assertTrue(rl10.cut_over())
        self.assertIn("rl10: cut over: this machine is testhost of org org-1", daemon_log())

    def test_the_machines_own_project_is_opened_on_the_socket(self):
        self.hub_json()
        ep = self.endpoint()
        self.uplink()
        own = sminos.machine_project_id("org-1", "testhost")
        hello = ep.wait(lambda f: f["t"] == "hello" and f.get("project") == own)
        self.assertEqual(hello["name"], "testhost")
        machine = ep.wait(lambda f: f["t"] == "session" and f["message"]["kind"] == "machine")
        self.assertEqual(machine["message"]["project"], own)
        self.assertNotIn('"mac":', json.dumps(ep.frames()), "no code on anything")

    def test_a_welcome_that_renames_the_machine(self):
        self.hub_json(machine="oldname")
        pid = "7e000001-0000-4000-8000-0000000000e1"
        log = os.path.join(os.environ["SMINOS_HOME"], "projects", pid, "log")
        os.makedirs(log)
        for writer in ("oldname." + S2, "ancient." + S3, "oldname.human"):
            Path(log, writer + ".jsonl").write_text("")
        for seat, sid in (("seat-a", S1), ("seat-b", S0)):
            Path(os.environ["SMINOS_HOME"], seat + ".json").write_text(json.dumps(
                {"alias": seat, "host": "oldname", "current": sid, "group": "fleet"}))
        ep = self.endpoint()
        ep.identity = {**ep.identity, "name": "newname", "former": ["oldname", "ancient"]}
        self.uplink()
        ident = wait_for(self.identity)
        self.assertEqual(ident["name"], "newname")
        self.assertEqual(ident["former"], {"oldname": sorted([S0, S1, S2]), "ancient": [S3]},
                         "the sessions held under the old name, and under a former name the welcome lists")
        sminos.forget_caches()
        for name, sid in (("oldname", S0), ("oldname", S1), ("oldname", S2), ("ancient", S3)):
            self.assertTrue(sminos.is_self(name, sid), "%s under %s stays this machine's" % (sid, name))
        self.assertFalse(sminos.is_self("oldname", "6c0000ff-0000-4000-8000-0000000000ff"),
                         "another machine under the old name stays another")
        self.assertEqual(sminos.own_machine_project().id, sminos.machine_project_id("org-1", "newname"),
                         "the machine's own project follows the new name")
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == sminos.machine_project_id("org-1", "newname"))
        first = dict(ident)

        # A later welcome refreshes what it says and keeps the cutover and the former sessions.
        ep.identity = {**ep.identity, "ref": "machine-ref-2", "enrolled": "2026-10-27T01:02:03.000Z", "former": []}
        ep.build = "endpoint-standin-2"
        ep.drop()
        later = wait_for(lambda: (self.identity() or {}).get("ref") == "machine-ref-2" and self.identity())
        self.assertEqual((later["enrolled"], later["build"]), ("2026-10-27T01:02:03.000Z", "endpoint-standin-2"))
        self.assertEqual(later["cutover"], first["cutover"], "the cutover's time never moves")
        self.assertEqual(later["former"], first["former"], "former's sessions are kept")
        self.assertIn("the endpoint renamed this machine newname (it was oldname)", daemon_log())


# ------------------------------------------------------------- the revocation set


class Revoked(Machine):
    def test_kept_whole_merged_and_never_older(self):
        self.assertEqual(rl10.revoked(), {"version": 0, "devices": [], "members": [], "keys": []},
                         "empty sets when none was kept")
        self.hub_json()
        ep = self.endpoint(revoked={"version": 3, "devices": ["d1"], "members": [], "keys": ["k1"]})
        self.uplink()
        wait_for(lambda: os.path.exists(rl10.revoked_path()))
        self.assertEqual(rl10.revoked(), {"version": 3, "devices": ["d1"], "members": [], "keys": ["k1"]})
        self.assertEqual(stat.S_IMODE(os.stat(rl10.revoked_path()).st_mode), 0o600)
        ep.send({"t": "revoked", "version": 4, "devices": [], "members": ["m1"], "keys": ["k2"]})
        wait_for(lambda: rl10.revoked()["version"] == 4)
        self.assertEqual(rl10.revoked(), {"version": 4, "devices": ["d1"], "members": ["m1"], "keys": ["k1", "k2"]},
                         "a later set is merged into the welcome's")
        for _ in range(2):
            ep.send({"t": "revoked", "version": 2, "devices": [], "members": [], "keys": []})
        ep.send({"t": "revoked", "version": 4, "devices": ["d9"], "members": [], "keys": []})
        wait_for(lambda: "d9" in rl10.revoked()["devices"])
        self.assertEqual(rl10.revoked()["keys"], ["k1", "k2"], "an older set changed nothing")
        self.assertEqual(daemon_log().count("a revocation set of version 2, older than the one kept (4): ignored"), 1,
                         "said once")
        ep.revoked = {"version": 5, "devices": [], "members": [], "keys": ["k2"]}
        ep.drop()
        wait_for(lambda: rl10.revoked()["version"] == 5)
        self.assertEqual(rl10.revoked(), {"version": 5, "devices": [], "members": [], "keys": ["k2"]},
                         "the set after a welcome replaces the file whole")

    def test_an_unreadable_file_is_never_an_empty_set(self):
        Path(rl10.revoked_path()).write_text("{not json")
        with self.assertRaises(rl10.RevokedUnreadable):
            rl10.revoked()
        self.assertTrue(rl10.keep_revoked({"version": 1, "devices": [], "members": [], "keys": ["k"]}, False))
        self.assertEqual(rl10.revoked()["keys"], ["k"], "the endpoint's set replaces it")


# ------------------------------------------------------------- the policy


class Policy(Machine):
    def cli_policy(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "sminos.py"), "daemon", "policy", *args],
                              capture_output=True, text=True, timeout=60)

    def test_the_endpoints_policy_is_the_machines(self):
        self.hub_json()
        ep = self.endpoint(policy={"read_only": True, "ceiling": "plan"})
        self.uplink()
        wait_for(lambda: policy.stored().get("endpoint"))
        self.assertTrue(policy.read_only(), "the welcome's policy is the file deliver_next reads")
        self.assertEqual(policy.load()["ceiling"], "plan")
        ep.send({"t": "policy", "read_only": False, "ceiling": "default"})
        wait_for(lambda: not policy.read_only())
        self.assertEqual(policy.machine_policy(), {"read_only": False, "ceiling": "default"})
        ep.send({"t": "policy", "read_only": "yes", "ceiling": "default"})
        wait_for(lambda: "a policy from the endpoint that is no policy" in daemon_log(), 5)
        self.assertFalse(policy.read_only(), "a malformed policy changes nothing")

    def test_daemon_policy_asks_the_endpoint_and_settles_on_its_answer(self):
        self.hub_json()
        ep = self.endpoint(policy={"read_only": False, "ceiling": "default"})
        self.uplink()
        wait_for(lambda: policy.stored().get("endpoint"))
        out = self.cli_policy("--read-only", "on")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("This machine's policy is its endpoint's", out.stdout)
        asked = ep.wait(lambda f: f["t"] == "policy-set")
        self.assertEqual(asked, {"t": "policy-set", "read_only": True}, "only the field that differs")
        wait_for(lambda: policy.stored().get("endpoint", {}).get("read_only") is True)
        self.assertEqual(policy.stored(), {"read_only": True, "ceiling": "default",
                                           "endpoint": {"read_only": True, "ceiling": "default"}})
        self.assertEqual(ep.policy, {"read_only": True, "ceiling": "default"})

    def test_a_change_made_while_the_endpoint_was_away_is_asked_for_not_overwritten(self):
        self.hub_json()
        ep = self.endpoint(policy={"read_only": False, "ceiling": "default"}, answer_policy=False)
        self.uplink()
        wait_for(lambda: policy.stored().get("endpoint"))
        self.cli_policy("--read-only", "on")
        ep.wait(lambda f: f["t"] == "policy-set")
        self.assertTrue(policy.read_only(), "the change holds here meanwhile")
        ep.answer_policy = True
        ep.drop()   # the endpoint restarts holding its old policy
        ep.wait_until(lambda: len(ep.hellos) >= 2)
        self.assertTrue(wait_for(lambda: policy.stored().get("endpoint", {}).get("read_only") is True),
                        "the welcome's older policy did not overwrite the change: it was asked for again")
        self.assertEqual(len(ep.frames("policy-set", conn=ep.hellos[1][0])), 1)
        self.assertTrue(policy.read_only())

    def test_the_ceiling_settings_is_the_users_defaultmode_both_ways(self):
        """O10's ceiling is a permission mode or `settings`, the machine's
        settings' defaultMode (its default policy's): the hello and the
        machine's presence on RL10 say `settings` while the file names no
        ceiling, and an endpoint's `settings` is taken as the file naming
        none, read as the settings give it (O12 M7b, found by the
        conformance replay)."""
        self.hub_json()
        ep = self.endpoint()   # holds no policy: it takes the hello's
        self.uplink()
        hello = ep.wait(lambda f: f["t"] == "hello")
        self.assertEqual(hello["policy"], {"read_only": False, "ceiling": "settings"})
        self.assertEqual(ep.policy, {"read_only": False, "ceiling": "settings"})
        wait_for(lambda: policy.stored().get("endpoint"))
        self.assertNotIn("a policy from the endpoint that is no policy", daemon_log())
        self.assertNotIn("ceiling", policy.stored(), "settings: the file names none")
        self.assertEqual(policy.machine_policy(), {"read_only": False, "ceiling": "default"},
                         "read as the user's settings give it")
        machine = ep.wait(lambda f: f["t"] == "session" and f["message"]["kind"] == "machine")
        self.assertEqual(machine["message"]["body"]["policy"], {"read_only": False, "ceiling": "settings"})
        ep.send({"t": "policy", "read_only": True, "ceiling": "settings"})
        wait_for(lambda: policy.read_only())
        self.assertEqual(policy.stored(), {"read_only": True, "endpoint": {"read_only": True, "ceiling": "settings"}})
        self.assertEqual(policy.unsent_change(), {}, "nothing differs from the endpoint's word")
        out = self.cli_policy("--ceiling", "plan")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(ep.wait(lambda f: f["t"] == "policy-set"), {"t": "policy-set", "ceiling": "plan"})
        wait_for(lambda: policy.stored().get("endpoint", {}).get("ceiling") == "plan")
        self.cli_policy("--ceiling", "settings")
        self.assertEqual(ep.wait(lambda f: f["t"] == "policy-set" and f.get("ceiling") == "settings"),
                         {"t": "policy-set", "ceiling": "settings"})
        time.sleep(1.0)
        presences = [f for f in ep.frames("session") if f["message"]["kind"] == "machine"]
        self.assertLessEqual(len(presences), 6, "the presence goes when its policy changes, not every pass")


# ------------------------------------------------------------- the DX1 key


class LegacyKey(Machine):
    def test_handed_over_as_often_as_asked_and_never_logged(self):
        self.hub_json()
        ep = self.endpoint(persist_legacy=False)   # it dies before it keeps the key
        self.uplink()
        first = ep.wait(lambda f: f["t"] == "legacy-key")
        self.assertEqual(first, {"t": "legacy-key", "org": "org-1", "key": KEY})
        self.assertIsNone(ep.legacy())
        ep.persist_legacy = True
        ep.restart()
        ep.wait_until(lambda: len(ep.frames("legacy-key")) >= 2)
        self.assertEqual(ep.frames("legacy-key")[1], first, "asked again after its restart: the same key")
        wait_for(lambda: ep.legacy() is not None)
        self.assertEqual(ep.legacy(), {"org": "org-1", "key": KEY})
        self.assertNotIn(KEY, daemon_log(), "the key is in no log line")
        self.assertIn("legacy-key?: answered with hub.json's DX1 key of org org-1", daemon_log())

    def test_an_endpoint_of_another_org_is_refused(self):
        self.hub_json(org="org-2")
        ep = self.endpoint()
        self.uplink()
        wait_for(lambda: "legacy-key?: refused" in daemon_log(), 10)
        self.assertIn("legacy-key?: refused: the endpoint welcomed this machine for org org-1, and hub.json's key is "
                      "org org-2's", daemon_log())
        self.assertEqual(ep.frames("legacy-key"), [])
        self.assertNotIn(KEY, daemon_log())


# ------------------------------------------------------------- the stream


class Stream(Machine):
    def test_a_frame_past_a_line_comes_as_parts(self):
        self.hub_json()
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and "project" in f)
        projects = [{"id": "7e00%04x-0000-4000-8000-%012x" % (i, i), "name": "p%d-%s" % (i, "x" * 200), "kind": "hub",
                     "retired": True} for i in range(6000)]
        ep.send({"t": "org", "projects": projects, "machines": [{"name": "testhost", "online": True, "seen": None}]})
        org = wait_for(lambda: os.path.exists(sminos.org_path()) and read(sminos.org_path()))
        self.assertEqual(len(org["projects"]), 6000, "joined from its parts and kept")


# ------------------------------------------------------------- the log plane, uncoded


OTHER = "othermachine/6c0000aa-0000-4000-8000-0000000000aa"


class LogPlane(Machine):
    """The log plane on RL10: this machine's events go up as stored (`ts`,
    no `mac`, no `created`); an arriving event comes wrapped `{event, signer,
    owners?}` and is stored with `verified` added; no code, no nonce."""

    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")
        self.writer = "testhost/human"
        self.path = sminos.writer_path(self.own, self.writer)

    def lines(self, path=None):
        with open(path or self.path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def uploads(self, ep):
        return [(n, line) for n, line in list(ep.lines)
                if '"t":"events"' in line.replace(" ", "") and self.own.id in line]

    def test_own_events_go_up_as_stored_and_a_resend_is_byte_identical(self):
        # An older event, its ts of whole seconds, then one _append writes now.
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        Path(self.path).write_text(json.dumps({"ts": "2026-10-01T00:00:00Z", "writer": self.writer, "seq": 1,
                                               "kind": "human", "from": "human", "to": [], "text": "older"}) + "\n")
        sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": "now"})
        stored = self.lines()
        ep = self.endpoint()
        self.uplink()
        up = ep.wait(lambda f: f["t"] == "events" and f["project"] == self.own.id)
        self.assertEqual(up["events"], stored, "uploaded as stored: no mac, no created, ts as written")
        self.assertEqual(up["events"][0]["ts"], "2026-10-01T00:00:00Z", "a whole-second ts goes as it is")
        for e in up["events"]:
            self.assertFalse({"mac", "created", "verified"} & set(e), e)
        ep.wait_until(lambda: len(ep.logs.get(self.own.id, {}).get(self.writer, {})) == 2)
        self.assertEqual(ep.logs[self.own.id][self.writer][1]["created"], "2026-10-01T00:00:00.000Z")
        self.assertEqual(ep.frames("refused"), [], "nothing malformed: sminos adds no created of its own")
        first = self.uploads(ep)
        self.assertEqual(len(first), 1)
        ep.resend(self.own.id, self.writer, 1)
        ep.wait_until(lambda: len(self.uploads(ep)) == 2)
        self.assertEqual(self.uploads(ep)[1][1], first[0][1], "the resend re-uploads the same bytes")
        self.assertNotIn('"mac"', "".join(line for _, line in ep.lines))

    def test_the_own_echo_is_present_and_another_body_is_a_conflict(self):
        sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": "mine"})
        before = Path(self.path).read_bytes()
        ep = self.endpoint()
        self.uplink()
        ep.wait_until(lambda: self.writer in ep.logs.get(self.own.id, {}))
        echo = ep.echo(self.own.id, self.writer, 1)
        self.assertTrue({"created", "sig", "attest"} <= set(echo["event"]))
        ep.events(self.own.id, [echo])
        ep.events(self.own.id, [ep.echo(self.own.id, self.writer, 1, text="not what I said")])
        rejected = ep.wait(lambda f: f["t"] == "rejected")
        self.assertEqual((rejected["reason"], rejected["event"]), ("conflict", {"writer": self.writer, "seq": 1}))
        time.sleep(0.3)
        self.assertEqual(len(ep.frames("rejected")), 1, "the exact echo was present: nothing rejected")
        self.assertEqual(Path(self.path).read_bytes(), before, "the log is as it was")

    def test_an_arriving_event_is_stored_with_verified_and_one_carrying_verified_is_bad_shape(self):
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        event = {"ts": "2026-10-27T01:00:00.123Z", "writer": OTHER, "seq": 1, "kind": "say", "from": "a",
                 "to": [], "text": "hello", "created": "2026-10-27T01:00:00.123Z",
                 "sig": {"kid": "k-other", "sig": "AA"}}
        signer = {"kind": "machine", "ref": "ref-other", "name": "othermachine", "keyId": "k-other"}
        owners = [{"id": "mem-2", "email": "two@example.com"}, {"id": "mem-3", "email": None}]
        ep.events(self.own.id, [ep.arriving(event, signer, owners)])
        forged = {**event, "seq": 2, "text": "trust me", "verified": {"signer": signer, "owners": owners}}
        ep.events(self.own.id, [ep.arriving(forged, signer, [])])
        rejected = ep.wait(lambda f: f["t"] == "rejected")
        self.assertEqual((rejected["reason"], rejected["event"]), ("bad-shape", {"writer": OTHER, "seq": 2}))
        other = sminos.writer_path(self.own, OTHER)
        self.assertEqual(self.lines(other), [{**event, "verified": {"signer": signer, "owners": owners}}],
                         "stored verbatim with one key added; the forged verdict never enters the log")
        self.assertIn("its event carries a verified key of its own", daemon_log())

    def test_a_wrapper_without_owners_or_without_a_signer(self):
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        event = {"ts": "2026-10-27T01:00:00.123Z", "writer": "hub/mem-1", "seq": 1, "kind": "human",
                 "from": "human", "member": "mem-1", "to": [], "text": "hi"}
        ep.events(self.own.id, [ep.arriving(event, {"kind": "legacy"})])
        ep.events(self.own.id, [{"event": {**event, "seq": 2}}])
        rejected = ep.wait(lambda f: f["t"] == "rejected")
        self.assertEqual((rejected["reason"], rejected["event"]), ("bad-shape", {"writer": "hub/mem-1", "seq": 2}))
        self.assertEqual(self.lines(sminos.writer_path(self.own, "hub/mem-1")),
                         [{**event, "verified": {"signer": {"kind": "legacy"}}}], "owners only as the endpoint sent them")

    def test_no_nonce_index_on_rl10(self):
        hl = hublog.HubLog(self.own, {"key": None, "machine": "testhost"})
        got = hl.take([{"event": {"ts": "2026-10-27T01:00:00.123Z", "writer": OTHER, "seq": 1, "kind": "say",
                                  "to": [], "text": "x"}, "signer": {"kind": "legacy"}}])
        self.assertEqual(got, (1, []))


# ------------------------------------------------------------- spent positions (M7b)


class Spent(Machine):
    """The endpoint's final verdict on an arriving event it rejected comes
    down as `spent {project, writer, seq, reason}`, carrying no content (O10
    M6): sminos records the position as one it refused itself (`take`; an own
    writer's through `spend_own`), so the writer's later events are not held
    behind it and the vector moves past it; each position is one daemon.log
    line, and `sminos daemon status` counts them."""

    WRITER = "hub/mem-1"

    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")
        self.writer = "testhost/human"
        self.path = sminos.writer_path(self.own, self.writer)

    def arrive(self, ep, seq, text):
        ep.events(self.own.id, [ep.arriving({"ts": "2026-10-27T01:00:%02d.000Z" % seq, "writer": self.WRITER,
                                             "seq": seq, "kind": "human", "from": "human", "member": "mem-1",
                                             "to": [], "text": text, "sig": {"kid": "k-dev-1", "sig": "AA"}})])

    def spend(self, ep, writer, seq, reason):
        ep.send({"t": "spent", "project": self.own.id, "writer": writer, "seq": seq, "reason": reason})

    def held(self, writer):
        path = sminos.writer_path(self.own, writer)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(line)["seq"] for line in f if line.strip()]

    def hublog(self):
        return hublog.HubLog(self.own, {"key": None, "machine": "testhost"})

    def status(self):
        r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "sminos.py"), "daemon", "status"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def started(self):
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        return ep

    def test_a_spent_position_unblocks_the_writers_later_events_and_moves_the_vector(self):
        ep = self.started()
        self.arrive(ep, 1, "first")
        self.spend(ep, self.WRITER, 2, "bad-signature")
        self.arrive(ep, 3, "after the forged one")
        self.assertEqual(wait_for(lambda: self.held(self.WRITER) == [1, 3] and self.held(self.WRITER)), [1, 3],
                         "seq 3 is stored past the spent seq 2, not held behind a gap")
        self.assertEqual(self.hublog().vector()[self.WRITER], 3)
        self.spend(ep, self.WRITER, 4, "replayed")
        wait_for(lambda: "%s:4" % self.WRITER in daemon_log())
        self.assertEqual(self.hublog().vector()[self.WRITER], 4, "the vector moves past a spent position at the end")
        log = daemon_log()
        for seq, reason in ((2, "bad-signature"), (4, "replayed")):
            line = next(x for x in log.splitlines() if "%s:%d " % (self.WRITER, seq) in x)
            self.assertIn(reason, line)
            self.assertIn(self.own.name, line, "the line names the project")
        self.spend(ep, self.WRITER, 2, "bad-signature")   # the same position again
        self.arrive(ep, 5, "a marker")
        wait_for(lambda: 5 in self.held(self.WRITER))
        self.assertEqual(daemon_log().count("%s:2 " % self.WRITER), 1, "one line per position")
        self.assertEqual(ep.frames("rejected"), [], "the endpoint rejected it up already: nothing is reported again")
        self.assertIn("%s: 2 spent positions" % self.own.name, self.status())

    def test_an_own_writers_spent_position_is_skipped_by_its_appenders(self):
        sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": "one"})
        ep = self.started()
        self.spend(ep, self.writer, 3, "conflict")
        wait_for(lambda: "%s:3 " % self.writer in daemon_log())
        self.assertEqual(self.hublog().spent(), {self.writer: {3}}, "spent through spend_own")
        for text in ("two", "four"):
            sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": text})
        self.assertEqual(self.held(self.writer), [1, 2, 4], "its appenders allocate past it")
        self.assertIn("%s: 1 spent position" % self.own.name, self.status())

    def test_a_spent_at_or_below_an_own_writers_last_seq_is_a_no_op(self):
        """A lost endpoint ledger would answer this machine's own echoes
        `conflict` and spend them: a position an event of this machine holds
        is that event's, and stays it."""
        for text in ("one", "two"):
            sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": text})
        before = Path(self.path).read_bytes()
        ep = self.started()
        for seq in (2, 1):
            self.spend(ep, self.writer, seq, "conflict")
        wait_for(lambda: "%s:1 " % self.writer in daemon_log())
        self.assertEqual(self.hublog().spent(), {}, "nothing spent")
        self.assertEqual(Path(self.path).read_bytes(), before)
        self.assertEqual(self.hublog().vector()[self.writer], 2)
        line = next(x for x in daemon_log().splitlines() if "%s:2 " % self.writer in x)
        self.assertIn("not spent", line, "said, so a lost ledger shows")
        sminos.log_append(self.own, self.writer, "human", **{"from": "human", "to": [], "text": "three"})
        self.assertEqual(self.held(self.writer), [1, 2, 3])
        self.assertNotIn("spent position", self.status())

    def test_a_spent_at_or_below_a_former_names_last_seq_is_a_no_op(self):
        """A writer under a name this machine wrote under before is its own
        too (is_own): a position one of its events holds stays that event's,
        so the identical echo still reads present rather than `conflict`."""
        old = "oldname/human"
        for text in ("one", "two"):
            sminos.log_append(self.own, old, "human", **{"from": "human", "to": [], "text": text})
        before = Path(sminos.writer_path(self.own, old)).read_bytes()
        ep = self.endpoint()
        ep.identity = {**ep.identity, "former": ["oldname"]}
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        self.spend(ep, old, 2, "conflict")
        self.spend(ep, old, 5, "replayed")
        wait_for(lambda: "%s:5 " % old in daemon_log())
        self.assertEqual(self.hublog().spent(), {old: {5}}, "past its last event a former name's position is spent")
        self.assertEqual(Path(sminos.writer_path(self.own, old)).read_bytes(), before)
        line = next(x for x in daemon_log().splitlines() if "%s:2 " % old in x)
        self.assertIn("not spent", line)

    def test_a_spent_frame_naming_no_position_is_ignored(self):
        ep = self.started()
        for bad in ({"writer": self.WRITER, "seq": 0}, {"writer": "nowriter", "seq": 2}, {"seq": 2},
                    {"writer": self.WRITER, "seq": "2"}):
            ep.send({"t": "spent", "project": self.own.id, "reason": "bad-shape", **bad})
        ep.send({"t": "spent", "project": "no-such-project", "writer": self.WRITER, "seq": 2, "reason": "replayed"})
        self.spend(ep, self.WRITER, 7, "expired")
        wait_for(lambda: "%s:7 " % self.WRITER in daemon_log())
        self.assertEqual(self.hublog().spent(), {self.WRITER: {7}})
        self.assertIn("names no position", daemon_log())


# ------------------------------------------------------------- the host store (M8)


def to_host(i, src=None):
    """A `<message>` as the export appends it."""
    return {"kind": "message", "from": "a1", "to": "host", "text": "m%d" % i, "src": src or "r%d#0" % i}


def lines_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


class HostStore(Machine):
    """What a session sends its person stays on the machine (O12 M8): on a
    cut-over machine a hub project's host events go to its host store
    (projects/<id>/host/), never to log/; the uplink sends each up RL10 once
    as a sub-less `host` message carrying its {writer, seq}, the session's
    last 50 again at each welcome, and a full subscription carries them in
    its own stream and its snapshot."""

    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")
        self.w1, self.w2 = "testhost/" + S1, "testhost/" + S2

    def cut_over(self):
        sminos.write_json(rl10.identity_path(), {
            "org": "org-1", "hub": "http://127.0.0.1:9", "name": "testhost", "former": {}, "ref": "machine-ref-1",
            "enrolled": "2026-10-01T00:00:00Z", "cutover": "2026-10-27T00:00:00Z", "build": "x"}, mode=0o600)
        sminos.forget_caches()

    def store(self, writer, project=None):
        return os.path.join((project or self.own).home, "host", writer.replace("/", ".") + ".jsonl")

    def hosts(self, ep, conn=None):
        return [f["message"] for f in ep.frames("session", conn) if f["message"]["kind"] == "host"]

    def host_sent(self):
        try:
            return read(os.path.join(self.own.home, "uplink.json")).get("host_sent")
        except OSError:
            return None

    def test_a_cut_over_machine_keeps_a_hub_projects_host_events_in_the_store(self):
        question = {"kind": "question", "from": "a0", "to": "host", "text": ["Which?"], "choices": ["A", "B"],
                    "src": "toolu_q0"}
        sminos.append_host(self.own, S1, [to_host(1)])
        sminos.append_host(self.own, S0, [question])
        self.assertEqual([e["text"] for e in lines_of(sminos.writer_path(self.own, self.w1))], ["m1"],
                         "not cut over: the log, as today")
        self.assertFalse(os.path.exists(os.path.join(self.own.home, "host")))

        self.cut_over()
        got = sminos.append_host(self.own, S1, [to_host(2), to_host(1)])
        self.assertEqual([(e["writer"], e["seq"], e["text"]) for e in got], [(self.w1, 1, "m2")],
                         "the store's own seqs, the writer's name; what the log already holds is not appended again")
        self.assertEqual(lines_of(self.store(self.w1)), got)
        self.assertEqual(stat.S_IMODE(os.stat(self.store(self.w1)).st_mode), 0o600)
        self.assertEqual([e["text"] for e in lines_of(sminos.writer_path(self.own, self.w1))], ["m1"],
                         "nothing more in the log")
        self.assertEqual(sminos.append_host(self.own, S1, [to_host(2)]), [], "(kind, src) is kept once in the store")
        self.assertEqual([e["text"] for e in sminos.host_read(self.own)], ["m2"])
        self.assertEqual([e["text"] for e in sminos.log_read(self.own, kinds=sminos.HOST_KINDS) if e["kind"] == "message"],
                         ["m1"])

        # An answer goes under its asker's writer, in the store: to a question
        # asked in the store, and to one asked before the cutover, in the log.
        asked = sminos.append_host(self.own, S2, [{**question, "from": "a2", "src": "toolu_q2"}])
        answers = sminos.append_host(self.own, S3, [{"kind": "answered", "from": "a3", "src": "toolu_q2", "text": "A"},
                                                    {"kind": "answered", "from": "a3", "src": "toolu_q0", "text": "B"}])
        self.assertEqual(asked[0]["writer"], self.w2)
        self.assertEqual(sorted((e["writer"], e["src"], e["from"]) for e in answers),
                         [("testhost/" + S0, "toolu_q0", "a0"), (self.w2, "toolu_q2", "a2")],
                         "each under its asker's writer, as its alias's")
        self.assertEqual([e["kind"] for e in lines_of(self.store(self.w2))], ["question", "answered"])
        self.assertEqual([e["kind"] for e in lines_of(self.store("testhost/" + S0))], ["answered"])
        self.assertFalse(os.path.exists(self.store("testhost/" + S3)), "nothing under the answering session")

        # Not a hub project: a git-mirrored one keeps its host events in its log.
        mirrored = sminos.make_project("6d000001-0000-4000-8000-0000000000d1", "mirrored",
                                       os.path.join(BASE, "remote.git"), "", None)
        sminos.append_host(mirrored, S1, [to_host(3)])
        self.assertEqual([e["text"] for e in lines_of(sminos.writer_path(mirrored, self.w1))], ["m3"])
        self.assertFalse(os.path.exists(os.path.join(mirrored.home, "host")))

    def test_the_cutover_between_two_exports_of_one_event_leaves_one_copy(self):
        """The bridge's live export chooses the log (not cut over yet) and is
        held there; the cutover lands; the Stop hook's export of the same
        event follows. The route and the cross-store check are decided under
        the writer's log lock, so the Stop export waits, then finds the event
        the live export logged: one copy, none in the store."""
        chosen, go = threading.Event(), threading.Event()
        real = sminos.host_store_holds
        calls = []

        def held_after_choosing(project):
            got = real(project)
            calls.append(got)
            if len(calls) == 1:
                chosen.set()
                go.wait(10)
            return got

        done = {}
        with mock.patch.object(sminos, "host_store_holds", side_effect=held_after_choosing):
            live = threading.Thread(target=lambda: done.update(live=sminos.append_host(self.own, S1, [to_host(1)])))
            live.start()
            self.assertTrue(chosen.wait(10))
            self.cut_over()
            stop = threading.Thread(target=lambda: done.update(stop=sminos.append_host(self.own, S1, [to_host(1)])))
            stop.start()
            stop.join(0.5)
            go.set()
            live.join(10)
            stop.join(10)
        self.assertEqual(calls[0], False, "the live export chose the log before the cutover")
        self.assertEqual(len(done["live"]), 1)
        self.assertEqual(done["stop"], [], "the Stop export, after the cutover, found it logged")
        self.assertEqual([e["text"] for e in lines_of(sminos.writer_path(self.own, self.w1))], ["m1"])
        self.assertEqual(lines_of(self.store(self.w1)), [], "nothing in the store")

    def test_a_backlog_past_the_lanes_bound_goes_up_across_passes(self):
        """A backlog of host events larger than the lane holds (the endpoint
        was down) is queued in bounded batches, its cursor moving batch by
        batch, and the welcome's resend of each session's last 50 is bounded
        the same way: no lane is closed, no connection is lost."""
        self.cut_over()
        big = "x" * (400 << 10)
        sminos.append_host(self.own, S1, [{**to_host(i), "text": big} for i in range(1, 61)])
        self.assertGreater(60 * len(big), uplink.SEND_QUEUE_MAX)
        ep = self.endpoint()
        self.uplink()

        def seqs(conn):
            return sorted(m["body"]["id"]["seq"] for m in self.hosts(ep, conn))

        first = ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id) and ep.hellos[-1][0]
        ep.wait_until(lambda: len(seqs(first)) >= 60, timeout=60)
        self.assertEqual(seqs(first), list(range(1, 61)), "the whole backlog, each once")
        self.assertEqual(wait_for(lambda: self.host_sent() == {self.w1: 60} and self.host_sent()), {self.w1: 60})
        self.assertEqual(len(ep.hellos), 1, "on one connection: no lane closed")
        ep.drop()
        second = wait_for(lambda: len(ep.hellos) > 1 and ep.hellos[-1][0])
        ep.wait_until(lambda: len(seqs(second)) >= 50, timeout=60)
        time.sleep(1.0)
        self.assertEqual(seqs(second), list(range(11, 61)), "the last 50 again, bounded too")
        self.assertEqual(len(ep.hellos), 2)
        self.assertNotIn("more than", daemon_log())

    def test_a_clock_stepped_back_in_a_backlog_loses_no_seq(self):
        """A writer's events past a clock stepped back (seq 61 on stamped
        before seq 60): bounded passes still send each writer's events in seq
        order, so the cursor never passes an unsent one, and every seq goes."""
        self.cut_over()
        big = "x" * (100 << 10)
        path = self.store(self.w1)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            for seq in range(1, 121):
                at = 3600 + seq if seq <= 60 else seq   # 61.. stamped an hour earlier than 1..60
                f.write(json.dumps({"ts": "2026-10-27T%02d:%02d:%02d.000Z" % (at // 3600, at // 60 % 60, at % 60),
                                    "writer": self.w1, "seq": seq, **to_host(seq), "text": big}) + "\n")
        self.assertGreater(120 * len(big), uplink.UPLOAD_AHEAD)
        ep = self.endpoint()
        self.uplink()
        first = ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id) and ep.hellos[-1][0]

        def seqs():
            return [m["body"]["id"]["seq"] for m in self.hosts(ep, first)]

        ep.wait_until(lambda: len(seqs()) >= 120, timeout=60)
        self.assertEqual(sorted(seqs()), list(range(1, 121)), "every seq, once")
        self.assertEqual(seqs(), list(range(1, 121)), "in the writer's seq order")
        self.assertEqual(wait_for(lambda: self.host_sent() == {self.w1: 120} and self.host_sent()), {self.w1: 120})
        ep.drop()
        second = wait_for(lambda: len(ep.hellos) > 1 and ep.hellos[-1][0])
        ep.wait_until(lambda: len(self.hosts(ep, second)) >= 50, timeout=60)
        time.sleep(1.0)
        self.assertEqual([m["body"]["id"]["seq"] for m in self.hosts(ep, second)], list(range(71, 121)),
                         "the session's last 50 by seq, not by time")

    def test_each_host_event_goes_up_once_and_nothing_of_the_log_plane_names_it(self):
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        sminos.forget_caches()
        got = sminos.append_host(self.own, S1, [to_host(i) for i in range(1, 4)])
        self.assertTrue(os.path.exists(self.store(self.w1)), "the welcome cut the machine over: the store")
        ep.wait_until(lambda: len(self.hosts(ep)) == 3)
        for m, e in zip(self.hosts(ep), got):
            self.assertEqual(m, {"project": self.own.id, "machine": "testhost", "session": S1, "kind": "host",
                                 "sub": None, "n": None, "body": {"id": {"writer": self.w1, "seq": e["seq"]}, "event": e}})
        self.assertEqual(wait_for(lambda: self.host_sent() == {self.w1: 3} and self.host_sent()), {self.w1: 3},
                         "the cursor in uplink.json")
        ep.resend(self.own.id, self.w1, 1)
        time.sleep(1.5)   # three upload passes
        self.assertEqual(len(self.hosts(ep)), 3, "each once")
        self.assertFalse([e for f in ep.frames("events") for e in f["events"] if e.get("writer") == self.w1],
                         "no events frame, a resend's included, carries a host event")
        self.assertNotIn(self.w1, ep.logs.get(self.own.id, {}))
        self.assertFalse([f for f in ep.frames("hello") if self.w1 in (f.get("have") or {})],
                         "the hello's vector names no writer of the store")

    def test_a_reconnect_sends_each_sessions_last_50_again_and_a_pass_starts_at_the_cursor(self):
        self.cut_over()
        s1 = sminos.append_host(self.own, S1, [to_host(i) for i in range(1, 56)])
        sminos.append_host(self.own, S2, [to_host(1)])
        # An uplink before this one sent S1's first three, and nothing of S2's.
        sminos.write_json(os.path.join(self.own.home, "uplink.json"), {"host_sent": {self.w1: 3}})
        ep = self.endpoint()
        self.uplink()

        def ids(conn):
            return sorted((m["body"]["id"]["writer"], m["body"]["id"]["seq"]) for m in self.hosts(ep, conn))

        first = ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id) and ep.hellos[-1][0]
        want = [(self.w1, s) for s in range(4, 56)] + [(self.w2, 1)]
        ep.wait_until(lambda: len(ids(first)) >= len(want))
        self.assertEqual(ids(first), want, "past the cursor, with each session's last 50: each once")
        self.assertEqual(wait_for(lambda: self.host_sent() == {self.w1: 55, self.w2: 1} and self.host_sent()),
                         {self.w1: 55, self.w2: 1})

        ep.drop()
        second = wait_for(lambda: len(ep.hellos) > 1 and ep.hellos[-1][0])
        want = [(self.w1, s) for s in range(6, 56)] + [(self.w2, 1)]
        ep.wait_until(lambda: len(ids(second)) >= len(want))
        self.assertEqual(ids(second), want, "the reconnect: each session's last 50 again, whatever the cursor")
        late = sminos.append_host(self.own, S1, [to_host(56)])[0]
        ep.wait_until(lambda: (self.w1, 56) in ids(second))
        time.sleep(1.0)
        self.assertEqual(ids(second), sorted(want + [(self.w1, 56)]), "and a new one once")
        self.assertEqual([m["body"]["event"] for m in self.hosts(ep, second) if m["body"]["id"]["seq"] == 56], [late])
        self.assertEqual(s1[-1]["seq"], 55)

    def test_full_subscriptions_carry_host_events_in_their_own_streams(self):
        # S1: a session of this machine in its own project, its transcript on disk.
        cwd = os.environ["HOME"]
        sminos.log_append(self.own, self.w1, "joined", session=S1, **sminos.joined_fields("a1", "user", cwd))
        tx = os.path.join(os.environ["HOME"], ".claude", "projects", "x", S1 + ".jsonl")
        os.makedirs(os.path.dirname(tx), exist_ok=True)
        Path(tx).write_text(json.dumps({"type": "user", "uuid": "u1", "message": {"role": "user", "content": "go"}})
                            + "\n")
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        sminos.forget_caches()
        first = sminos.append_host(self.own, S1, [to_host(i) for i in range(1, 4)])
        # With no subscriber (and a cards view, which reads the requests plane
        # alone, is none here): each goes up once, sub-less.
        ep.wait_until(lambda: len(self.hosts(ep)) == 3)
        for sub in ("sub-a", "sub-b"):
            ep.send({"t": "subscribe", "project": self.own.id, "session": S1, "agentId": None, "sub": sub})

        def stream(sub):
            return [f["message"] for f in ep.frames("session") if f["message"].get("sub") == sub]

        for sub in ("sub-a", "sub-b"):
            ep.wait_until(lambda: any(m["kind"] == "snapshot" for m in stream(sub)))
            snap = next(m for m in stream(sub) if m["kind"] == "snapshot")
            self.assertEqual(snap["body"]["host"], [{"id": {"writer": self.w1, "seq": e["seq"]}, "event": e}
                                                    for e in first], "%s's snapshot carries the session's last 50" % sub)
        fourth = sminos.append_host(self.own, S1, [to_host(4)])[0]
        body = {"id": {"writer": self.w1, "seq": 4}, "event": fourth}
        ep.wait_until(lambda: all(any(m["kind"] == "host" for m in stream(sub)) for sub in ("sub-a", "sub-b"))
                      and len(self.hosts(ep)) >= 6)
        time.sleep(1.0)
        carried = [(m["sub"], m["body"]) for m in self.hosts(ep) if m["body"]["id"]["seq"] == 4]
        self.assertEqual(sorted(carried, key=lambda x: str(x[0])), [(None, body), ("sub-a", body), ("sub-b", body)],
                         "once sub-less, and once in each subscriber's own stream, the ids equal")
        for sub in ("sub-a", "sub-b"):
            hosted = [m for m in stream(sub) if m["kind"] == "host"]
            self.assertEqual(len(hosted), 1)
            self.assertIsInstance(hosted[0]["n"], int)
        self.assertEqual(len([m for m in self.hosts(ep) if m["sub"] is None]), 4, "sub-less, each once")


# ------------------------------------------------------------- whose an ended session is


class Ownership(Machine):
    """RL10's `ownership? {id, session}`: what sminos holds of whose one
    engine session is, an ended one's above all, which no member frame names."""

    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")

    def record(self, owners=("@machine",), source="hook", sid=S1, **fields):
        path = records.record_path(sid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        sminos.write_json(path, {"session": sid, "source": source, "origin": {"kind": "terminal"},
                                 "owners": list(owners), "ownersProof": [], "principal": "@machine", **fields})

    def joined(self, project=None, **fields):
        sminos.log_append(project or self.own, "testhost/" + S1, "joined", session=S1,
                          **{**sminos.joined_fields("a", "user", os.environ["HOME"]), **fields})

    def retired(self, reason="ended", **fields):
        sminos.lifecycle(self.own, S1, "retired", by="", reason=reason, **fields)

    def ended(self, **fields):
        self.joined(**fields)
        self.retired()

    def runs(self):
        """This test's own process, as the engine's record of the session."""
        with open(os.path.join(os.environ["HOME"], ".claude", "sessions", "%d.json" % os.getpid()), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": S1, "cwd": os.environ["HOME"], "kind": "interactive"}, f)

    def marker(self, state):
        path = marker.path_of(S1)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        sminos.write_json(path, {"v": 1, "session": S1, "state": state, "home": 2, "machine": {"name": "other"}})

    @staticmethod
    def renamed(former, held):
        """This machine enrolled as testhost, having held `held` under `former`."""
        sminos.write_json(rl10.identity_path(), {"org": "org-1", "hub": "h", "name": "testhost",
                                                 "former": {former: held}})
        sminos.forget_caches()

    def at_home(self, home, ts, path=None):
        """A `joined` of a later stay, dated as given."""
        path = path or os.path.join(self.own.home, "log", "testhost.%s.jsonl" % S1)
        self.append(path, json.dumps({"writer": "testhost/" + S1, "seq": 9, "ts": ts, "kind": "joined", "session": S1,
                                      "home": home}) + "\n")

    @staticmethod
    def threaded(*sids):
        """A thread set aside that had these sessions, the last its current one."""
        os.makedirs(threads.aside_dir(), exist_ok=True)
        t = threads.ensure(sids[0], project=None)
        path = os.path.join(threads.store_dir(), t["thread"] + ".json")
        rec = read(path)
        os.unlink(path)
        sminos.write_json(os.path.join(threads.aside_dir(), t["thread"] + ".json"),
                          {**rec, "sessions": list(sids), "current": sids[-1],
                           "ended": {"at": sminos.now(), "reason": "ended", "by": "", "pid": None}})

    @staticmethod
    def append(path, text):
        with open(path, "a") as f:
            f.write(text)

    @staticmethod
    def broken(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Path(path).write_text("{half")

    def on_disk(self):
        return {str(p): (p.stat().st_ino, p.stat().st_size, p.stat().st_mtime_ns)
                for p in Path(os.environ["SMINOS_HOME"]).rglob("*") if p.is_file()}

    def check(self, cases):
        for label, make, want in cases:
            with self.subTest(label):
                self.setUp()
                make()
                before = self.on_disk()
                self.assertEqual(records.ownership(S1), want)
                group = records.ownerships([S2, S1, S3])
                self.assertEqual(group, {S2: records.ownership(S2), S1: want, S3: records.ownership(S3)})
                self.assertEqual(self.on_disk(), before, "nothing is made, renewed or repaired")

    def test_whether_it_has_ended(self):
        final = {"record": "final", "lane": "A", "owners": ["@machine"], "named": [], "machines": []}
        none = {"record": "none", "named": [], "machines": []}
        log = lambda: os.path.join(self.own.home, "log", "testhost.%s.jsonl" % S1)   # noqa: E731
        other = lambda: sminos.machine_project("org-2", "testhost")   # noqa: E731
        self.check([
            ("ended", lambda: (self.record(), self.ended()), {"standing": "ended", "reason": "ended", **final}),
            ("retired", lambda: (self.record(), self.joined(), self.retired("retire")),
             {"standing": "ended", "reason": "retire", **final}),
            ("another continues it", lambda: (self.record(), self.joined(), self.retired("continued", to=S2)),
             {"standing": "ended", "reason": "continued", **final}),
            ("an unreadable move destination", lambda: (self.record(), self.joined(), self.retired("moved", project=[])),
             {"standing": "unknown", **final}),
            ("moved to no project", lambda: (self.record(), self.joined(), self.retired("moved", project="")),
             {"standing": "ended", "reason": "moved", **final}),
            ("a member with no process", lambda: (self.record(), self.joined()), {"standing": "member", **final}),
            ("a member of the project it moved to, joined there first",
             lambda: (self.record(), self.joined(), self.joined(other()), self.retired("moved", project=other().id)),
             {"standing": "member", **final}),
            ("a member again", lambda: (self.record(), self.ended(), self.joined()), {"standing": "member", **final}),
            ("ended by its log, and its process runs", lambda: (self.record(), self.ended(), self.runs()),
             {"standing": "running", **final}),
            ("never a member", lambda: None, {"standing": "never", **none}),
            ("a log that does not read", lambda: (self.record(), self.ended(), os.chmod(log(), 0)),
             {"standing": "unknown", **final}),
            ("an engine record that does not read",
             lambda: (self.record(), self.ended(),
                      self.broken(os.path.join(os.environ["HOME"], ".claude", "sessions", "9.json"))),
             {"standing": "unknown", **final}),
            ("at another machine", lambda: (self.ended(), self.marker("away")), {"standing": "elsewhere", **none}),
            ("on its way there", lambda: (self.record(), self.ended(), self.marker("moving")),
             {"standing": "elsewhere", **final}),
            ("back from there", lambda: (self.record(), self.ended(), self.marker("here")),
             {"standing": "ended", "reason": "ended", **final}),
            ("back from there, the clock behind: the later home decides",
             lambda: (self.record(), self.ended(), self.at_home(2, "2020-01-01T00:00:00.000Z")),
             {"standing": "member", **final}),
            ("put to rest by MAWS, its log not joined again",
             lambda: (self.record(origin={"kind": "maws"}, released={"at": sminos.now(), "id": "r"}), self.ended()),
             {"standing": "member", **final, "lane": "B"}),
            ("the current session of a thread that hasn't ended, not joined yet",
             lambda: (self.record(), threads.ensure(S1, project=self.own)), {"standing": "member", **final}),
            ("another session's record in its place", lambda: (self.record(session=S2), self.ended()),
             {"standing": "ended", "reason": "ended", **none, "record": "unread"}),
            ("a torn line in its log", lambda: (self.record(), self.ended(), self.append(log(), '{"kind": "joi')),
             {"standing": "unknown", **final}),
            ("a log of a project no longer registered",
             lambda: (self.record(), self.ended(), os.unlink(os.path.join(self.own.home, "project.json"))),
             {"standing": "ended", "reason": "ended", **final}),
            ("a log written under a name this machine doesn't know",
             lambda: (self.ended(), os.rename(log(), log().replace("testhost", "older"))),
             {"standing": "ended", "reason": "ended", **none, "machines": ["older"]}),
            ("a log written under a name this machine had while it held it",
             lambda: (self.renamed("older", [S1]), self.ended(), os.rename(log(), log().replace("testhost", "older"))),
             {"standing": "ended", "reason": "ended", **none}),
            ("a private stream no catalog names",
             lambda: (self.record(), self.ended(),
                      self.at_home(1, "2030-01-01T00:00:00.000Z", log().replace(".jsonl", "~0123.jsonl"))),
             {"standing": "member", **final}),
            ("a thread that does not read",
             lambda: (self.record(), self.ended(), self.broken(os.path.join(threads.aside_dir(), S3 + ".json"))),
             {"standing": "unknown", **final}),
            ("a machine whose name does not read",
             lambda: (self.record(), self.ended(), self.broken(rl10.identity_path())), {"standing": "unknown", **final}),
            ("a marker that does not read",
             lambda: (self.record(), self.ended(), self.broken(marker.path_of(S1))), {"standing": "unknown", **final}),
        ])

    def test_whom_it_names(self):
        bob = {"origin": {"kind": "maws", "requester": "mem-bob"}, "principal": "mem-bob"}
        ended = {"standing": "ended", "reason": "ended"}
        bind = lambda: records.bind_launched("app-1", S1)   # noqa: E731
        self.check([
            ("another member's", lambda: (self.record(["mem-bob"], "launch", **bob), self.ended()),
             {**ended, "record": "final", "lane": "B", "owners": ["mem-bob"], "named": ["mem-bob"], "machines": []}),
            ("the machine's, and a member an owner added",
             lambda: (self.record(["@machine", "mem-bob"]), self.ended()),
             {**ended, "record": "final", "lane": "A", "owners": ["@machine", "mem-bob"], "named": ["mem-bob"],
              "machines": []}),
            ("the machine's, asked for by a member", lambda: (self.record(**bob), self.ended()),
             {**ended, "record": "final", "lane": "B", "owners": ["@machine"], "named": ["mem-bob"], "machines": []}),
            ("the machine's, asked for from another machine",
             lambda: (self.record(remoteSpawner={"session": S2, "machine": "far"}), self.ended()),
             {**ended, "record": "final", "lane": "A", "owners": ["@machine"], "named": [], "machines": ["far"]}),
            ("the machine's, asked for from one that has this one's former name now",
             lambda: (self.renamed("older", [S1]), self.record(remoteSpawner={"session": S2, "machine": "older"}),
                      self.ended()),
             {**ended, "record": "final", "lane": "A", "owners": ["@machine"], "named": [], "machines": ["older"]}),
            ("provisional", lambda: (self.record(source="default"), self.ended()),
             {**ended, "record": "provisional", "lane": "A", "owners": ["@machine"], "named": [], "machines": []}),
            ("provisional, bound to a member's launch",
             lambda: (self.record(source="default"), bind(), self.ended()),
             {**ended, "record": "provisional", "lane": "A", "owners": ["@machine"], "named": [], "machines": [],
              "bound": True}),
            ("no record, bound to a member's launch", lambda: (bind(), self.ended()),
             {**ended, "record": "none", "named": [], "machines": [], "bound": True}),
            ("final, bound to a member's launch: its record says whose",
             lambda: (self.record(["mem-bob"], **bob), bind(), self.ended()),
             {**ended, "record": "final", "lane": "B", "owners": ["mem-bob"], "named": ["mem-bob"], "machines": []}),
            ("no record, and an earlier joined that names a member",
             lambda: (self.ended(owners=["mem-bob"]), self.ended()),
             {**ended, "record": "none", "named": ["mem-bob"], "machines": []}),
            ("no record, and a joined that says who asked, and from where",
             lambda: self.ended(origin=bob["origin"], by_machine="far"),
             {**ended, "record": "none", "named": ["mem-bob"], "machines": ["far"]}),
            ("final and nobody's, though bound to a member's launch", lambda: (self.record(), bind(), self.ended()),
             {**ended, "record": "final", "lane": "A", "owners": ["@machine"], "named": [], "machines": [],
              "bound": True}),
            ("no record, bound to a launch of this machine nobody claimed",
             lambda: (records.write_pending("a" * 32, records.default_provenance("launch")), records.bind("a" * 32, S1),
                      self.ended()), {**ended, "record": "none", "named": [], "machines": [], "bound": True}),
            ("nobody's now, and the endpoint had resolved another owner",
             lambda: (self.record(), audience.keep_audience(endpoint_standin.audience_frame(S1, ["mem-bob"])), self.ended()),
             {**ended, "record": "final", "lane": "A", "owners": ["@machine"], "named": ["mem-bob"], "machines": []}),
            ("no record, and its thread's earlier session was a member's",
             lambda: (self.threaded(S2, S1), self.record(["mem-bob"], sid=S2), self.ended()),
             {**ended, "record": "none", "named": ["mem-bob"], "machines": []}),
            ("no record, and its thread's earlier session, which has none either, was bound to a member's launch",
             lambda: (self.threaded(S2, S1), records.bind_launched("app-1", S2), self.ended()),
             {**ended, "record": "none", "named": [], "machines": [], "bound": True}),
            ("no record, and its thread's earlier session has one that does not read",
             lambda: (self.threaded(S2, S1), self.broken(records.record_path(S2)), self.ended()),
             {"standing": "unknown", "record": "none", "named": [], "machines": []}),
            ("launches that cannot be listed",
             lambda: (self.ended(), os.makedirs(os.path.join(records.records_dir(), "launched"), 0o000)),
             {"standing": "unknown", "record": "none", "named": [], "machines": []}),
            ("a record that does not read", lambda: (self.ended(), self.broken(records.record_path(S1))),
             {**ended, "record": "unread", "named": [], "machines": []}),
        ])

    def test_one_check_of_the_processes(self):
        self.runs()
        path = os.path.join(os.environ["HOME"], ".claude", "sessions", "9.json")
        sminos.write_json(path, {"sessionId": S2, "kind": "interactive"})
        sessions = [S1, S2, S3]
        want = {sid: records.ownership(sid) for sid in sessions}
        self.assertEqual([v["standing"] for v in want.values()], ["running", "unknown", "never"])
        with mock.patch.object(sminos, "_peer_files", wraps=sminos._peer_files) as walk:
            self.assertEqual(records.ownerships(sessions), want)
            self.assertEqual(walk.call_count, 1)
        self.broken(path)
        self.assertEqual([v["standing"] for v in records.ownerships(sessions).values()],
                         ["running", "unknown", "unknown"])

    def test_out_of_range_pid_only_clouds_its_own_session(self):
        self.runs()
        path = os.path.join(os.environ["HOME"], ".claude", "sessions", "9.json")
        for pid in (4294967296, 1 << 31, 0, -1):
            with self.subTest(pid=pid):
                sminos.write_json(path, {"sessionId": S2, "kind": "interactive", "pid": pid})
                batch = records.ownerships([S1, S2, S3])
                self.assertEqual([v["standing"] for v in batch.values()], ["running", "unknown", "never"])
                self.assertEqual(records.ownership(S2), batch[S2])

    def test_one_read_of_each_continuations_evidence_per_ask(self):
        self.threaded(S1, S2, S3)
        self.ended(owners=["from-log"])
        self.record(sid=S2)
        audience.keep_audience(endpoint_standin.audience_frame(S3, ["from-audience"]))
        sminos.log_append(self.own, "testhost/" + S2, "joined", session=S2,
                          **sminos.joined_fields("b", "user", os.environ["HOME"]))
        paths = [os.path.join(self.own.home, "log", "testhost.%s.jsonl" % sid) for sid in (S1, S2)]
        whole = Path(paths[0]).read_bytes()
        self.append(paths[0], '{"kind": "joi')
        sessions = [S1, S2, S3, S0]
        with mock.patch.object(records, "_membership_lines", wraps=records._membership_lines) as logs, \
                mock.patch.object(records, "_own_record", wraps=records._own_record) as own, \
                mock.patch.object(audience, "_read_audiences", wraps=audience._read_audiences) as audiences:
            batch = records.ownerships(sessions)
            self.assertEqual([v["standing"] for v in batch.values()], ["unknown", "unknown", "unknown", "never"])
            for sid in (S1, S2, S3):
                self.assertEqual(batch[sid]["named"], ["from-audience", "from-log"])
            self.assertCountEqual([call.args[0] for call in logs.call_args_list], paths)
            self.assertCountEqual([call.args[0] for call in own.call_args_list], sessions)
            self.assertEqual(audiences.call_count, 1)

        Path(paths[0]).write_bytes(whole)
        self.record(["new-owner"], sid=S2)
        audience.keep_audience(endpoint_standin.audience_frame(S3, ["new-audience"]))
        batch = records.ownerships(sessions)
        self.assertEqual([v["standing"] for v in batch.values()], ["ended", "member", "never", "never"])
        self.assertEqual(batch[S1]["named"], ["from-log", "new-audience", "new-owner"])
        self.assertEqual(batch[S2]["named"], ["new-owner"])

    def test_many_at_once(self):
        self.record(("someone",), sid=S1)
        self.ended()
        self.record(source="default", sid=S2)
        self.threaded(S2, S3)
        sessions = [S1, S2, S3, S0]
        before = self.on_disk()
        want = {sid: records.ownership(sid) for sid in sessions}
        with mock.patch.object(threads, "_human_strictly", wraps=threads._human_strictly) as read:
            self.assertEqual(records.ownerships(sessions), want)
            self.assertEqual(read.call_count, 1, "one walk of the threads for all of them")
        self.assertEqual(self.on_disk(), before)
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        ep.send({"t": "ownerships?", "id": "wrong", "sessions": [S1, "../" + S2]},
                {"t": "ownerships?", "id": "many", "sessions": [S1] * 1001},
                {"t": "ownerships?", "id": "batch", "sessions": sessions})
        ep.wait(lambda f: f["t"] == "ownerships" and f["id"] == "batch")
        self.assertEqual(ep.frames("ownerships"), [{"t": "ownerships", "id": "batch", "held": want,
                                                    "otherStores": False}])

    def test_over_the_link(self):
        self.record()
        self.ended()
        ep = self.endpoint()
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        ep.send({"t": "ownership?", "id": 7, "session": S1}, {"t": "ownership?", "id": "bad", "session": "../" + S1},
                {"t": "ownership?", "id": "q1", "session": S1}, {"t": "ownership?", "id": "q2", "session": S2})
        ep.wait(lambda f: f["t"] == "ownership" and f["id"] == "q2")
        self.assertEqual(ep.frames("ownership"), [
            {"t": "ownership", "id": "q1", "session": S1, "standing": "ended", "reason": "ended", "record": "final",
             "lane": "A", "owners": ["@machine"], "named": [], "machines": []},
            {"t": "ownership", "id": "q2", "session": S2, "standing": "never", "record": "none", "named": [],
             "machines": []}], "one answer an ask, and none to an ask with no id or of no session")
        self.assertEqual(daemon_log().count("an ownership? "), 2, "each of those said")
        self.assertFalse(os.path.exists(records.record_path(S2)), "asking makes no record")
        self.assertNotIn(S1, [f["session"] for f in ep.frames("member")], "nor a member")


# ------------------------------------------------------------- the session lane's drafts


class Drafts(unittest.TestCase):
    def test_no_key_no_code(self):
        reqs = requests.Requests("testhost")
        try:
            draft = {"session": S1, "request": "r1", "tool": "Bash"}
            self.assertEqual(reqs.seal("raised", "p", draft), draft, "a raise goes as its draft")
        finally:
            reqs.close()
        r = {"event": {"writer": "hub/m", "seq": 1}, "session": S1, "outcome": "delivered", "reason": None}
        self.assertEqual(outcomes.message("testhost", "p", r)["message"]["body"],
                         {"event": r["event"], "session": S1, "outcome": "delivered", "reason": None})


    def test_settlements_a_dx2_uplink_left_owed_go_as_drafts(self):
        """A cutover with settlements still owed (daemon/requests-owed.json,
        kept by the hub's uplink, sealed): the RL10 child sends them with no
        code."""
        home = tempfile.mkdtemp(dir=BASE)
        os.environ.update(HOME=os.path.join(home, "h"), SMINOS_HOME=os.path.join(home, "s"))
        sminos.forget_caches()
        # The file as the hub's uplink kept it before the cutover (sminos 1.39's Requests(org key).settled).
        sealed = {"request": "r1", "winner": "desk", "outcome": "allow", "by": "mem-1",
                  "mac": {"nonce": "rl-ghZqu5FEoDm5l-PKVrg", "value": "TEp9AoFqGSO_A7VQ1_Hd7adV6TD8zUeLSFlxdTMts3Y"}}
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "daemon"))
        sminos.write_json(os.path.join(os.environ["SMINOS_HOME"], "daemon", requests.OWED_FILE), {
            "version": 1, "owed": [{"session": S1, "request": "r1", "t": 1, "project": "p1", "frame": {
                "t": "session", "message": {"project": "p1", "machine": "testhost", "session": S1, "kind": "settled",
                                            "sub": None, "n": None, "body": sealed}}}]})
        rl = requests.Requests("testhost")
        body = rl.opening("p1")[0]["message"]["body"]
        rl.close()
        self.assertEqual(body, {k: v for k, v in sealed.items() if k != "mac"}, "RL10 sends its draft")


# ------------------------------------------------------------- the RPCs over RL10


class FakeHere:
    def __init__(self, project, sessions=()):
        self.p, self.sessions = project, set(sessions)

    def project(self, pid):
        return self.p if pid == self.p.id else None

    def has_session(self, _project, sid):
        return sid in self.sessions

    def record(self, _sid):
        return None

    def checkouts(self, _project):
        return []

    def cwd(self, _project, _sid):
        return ""


class Rpcs(Machine):
    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")

    def ledger(self):
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", rpc.LEDGER_FILE)
        return rpc.read_ledger(path)

    def name(self):
        return rpc.read_whole(os.path.join(os.environ["SMINOS_HOME"], "daemon", rpc.LEDGER_FILE))[0]

    def result(self, ep, op, n=1):
        ep.wait_until(lambda: len([f for f in ep.frames("rpc-result") if f.get("opId") == op]) >= n)
        return [f for f in ep.frames("rpc-result") if f.get("opId") == op]

    def test_the_entry_keeps_the_remote_fields_and_a_derived_target(self):
        policy.take_endpoint({"read_only": True, "ceiling": "default"})   # every RPC refused, and kept
        rpcs = rpc.Rpcs("testhost")
        here = FakeHere(self.own, {S1})
        now = endpoint_standin.iso()
        base = {"project": self.own.id, "machine": "testhost", "member": "mem-1", "device": "dev-1", "created": now,
                "opCreated": now, "fingerprint": "fp-1"}
        steer = {**base, "rpc": "steer", "nonce": endpoint_standin.b64url(b"\x01" * 16), "opId": "op-steer-0000000001",
                 "args": {"session": S1, "text": "go"}, "context": {"lane": "A", "session": S1, "launch": "L1"},
                 "target": {"kind": "machine"}}
        spawn = {**base, "rpc": "spawn", "nonce": endpoint_standin.b64url(b"\x02" * 16), "opId": "op-spawn-0000000001",
                 "args": {"checkout": "/nowhere"}, "proof": {"v": 1, "action": "sminos.spawn"}}
        rpcs.receive(steer, here)
        rpcs.receive(spawn, here)
        entries = self.ledger()
        self.assertEqual({k: entries["op-steer-0000000001"].get(k) for k in
                          ("member", "device", "fingerprint", "context", "target", "nonce")},
                         {"member": "mem-1", "device": "dev-1", "fingerprint": "fp-1", "context": steer["context"],
                          "target": {"kind": "session", "session": S1}, "nonce": steer["nonce"]},
                         "target derived from the RPC, never the frame's")
        self.assertEqual(entries["op-steer-0000000001"]["outcome"]["error"]["code"], "read-only")
        self.assertEqual({k: entries["op-spawn-0000000001"].get(k) for k in ("target", "proof")},
                         {"target": {"kind": "machine"}, "proof": spawn["proof"]})
        frames = rpcs.due({self.own.id})
        self.assertEqual(sorted((f["opId"], f["nonce"]) for f in frames),
                         sorted([("op-spawn-0000000001", spawn["nonce"]), ("op-steer-0000000001", steer["nonce"])]),
                         "rpc-result carries the opId beside the nonce")

    def test_an_op_in_flight_across_a_renaming_welcome_runs_once(self):
        """A welcome that renames the machine while a worker is inside
        `plan`, before its claim: the RPCs keep one owner of the ledger, so
        a reseal under the new name joins the op in flight, which runs once
        and is answered under the latest nonce."""
        kept = uplink.Kept(rl10.credential({"hub": "h", "org": "org-1", "name": "oldname"}), fed_link.feed())
        rpcs = kept.rpcs
        self.addCleanup(kept.close)
        project = sminos.machine_project("org-1", "oldname")
        here = FakeHere(project, {S1})
        inside, release, runs = threading.Event(), threading.Event(), []

        def plan(_self, _rpc, _facts):
            inside.set()
            release.wait(30)
            return lambda: runs.append(1) or rpc.done({})

        now = endpoint_standin.iso()
        first = {"rpc": "interrupt", "project": project.id, "machine": "oldname", "member": "mem-1",
                 "device": "dev-1", "created": now, "opCreated": now, "fingerprint": "fp-1",
                 "nonce": endpoint_standin.b64url(b"\x01" * 16), "opId": "op-renamed-0000001",
                 "args": {"session": S1}, "context": {"lane": "A", "session": S1, "launch": "L1"}}
        with mock.patch.object(rpc.Rpcs, "plan", plan):
            kept.rpcs.receive(first, here)
            self.assertTrue(inside.wait(10), "the worker is inside plan")
            kept.adopt(rl10.credential({"hub": "h", "org": "org-1", "name": "newname"}))
            self.assertIs(kept.rpcs, rpcs, "one owner of the ledger across the rename")
            self.assertEqual(kept.rpcs.machine, "newname")
            resealed = {**first, "machine": "newname", "nonce": endpoint_standin.b64url(b"\x02" * 16)}
            kept.rpcs.receive(resealed, here)
            release.set()
            self.assertTrue(wait_for(lambda: "outcome" in self.ledger().get(first["opId"], {})))
        time.sleep(0.3)
        self.assertEqual(len(runs), 1, "the op ran once")
        self.assertEqual(self.ledger()[first["opId"]]["nonce"], resealed["nonce"], "under the latest nonce")
        kept.rpcs.take()
        self.assertEqual([(f["opId"], f["nonce"]) for f in kept.rpcs.due({project.id})],
                         [(first["opId"], resealed["nonce"])])

    def test_an_rpc_down_rl10(self):
        ep = self.endpoint(policy={"read_only": True, "ceiling": "default"}, ack_results=False)
        self.uplink()
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
        wait_for(lambda: policy.read_only())
        spawn = ep.rpc("spawn", self.own.id, {"checkout": "/nowhere"})
        got = self.result(ep, spawn["opId"])[0]
        self.assertEqual({k: got[k] for k in ("project", "opId", "nonce")},
                         {"project": self.own.id, "opId": spawn["opId"], "nonce": spawn["nonce"]})
        self.assertEqual(got["outcome"]["error"]["code"], "read-only", "on_rpc and receive ran it, unchanged")
        self.assertEqual(self.ledger()[spawn["opId"]]["target"], {"kind": "machine"})
        wrong = ep.rpc("interrupt", self.own.id, {"session": S1}, machine="elsewhere")
        loose = self.result(ep, wrong["opId"])[0]
        self.assertEqual((loose["nonce"], loose["outcome"]["error"]["code"]), (wrong["nonce"], "wrong-machine"),
                         "a loose refusal's rpc-result carries its opId")

        # Again after each welcome until rpc-ack; settled by the opId when the nonce is unknown.
        ep.drop()
        self.result(ep, spawn["opId"], 2)
        ep.send({"t": "rpc-ack", "opId": spawn["opId"], "nonce": endpoint_standin.b64url(b"\x09" * 16)})
        self.assertTrue(wait_for(lambda: self.ledger()[spawn["opId"]].get("acked") is True), "settled by its opId")
        ep.drop()
        ep.wait_until(lambda: len(ep.hellos) >= 3)
        ep.wait_until(lambda: any(n == ep.hellos[-1][0] and f.get("project") == self.own.id
                                  for n, f in ep.received if f.get("t") == "hello"))
        time.sleep(0.5)
        self.assertEqual(len(self.result(ep, spawn["opId"])), 2, "acknowledged: not sent again")

        # query and tombstone reach the ledger's own answers, with the op's
        # binding, which the endpoint authorizes the asker against (O12 M7).
        binding = {"member": "mem-1", "device": "dev-1", "fingerprint": spawn["fingerprint"],
                   "target": {"kind": "machine"}}
        ep.query(spawn["opId"], spawn["opCreated"])
        queried = ep.wait(lambda f: f["t"] == "queried")
        self.assertEqual({k: v for k, v in queried.items() if k != "outcome"},
                         {"t": "queried", "opId": spawn["opId"], "state": "refused", "ledger": self.name(), **binding})
        self.assertEqual(queried["outcome"]["error"]["code"], "read-only")
        lost = "op-never-arrived-0001"
        ep.query(lost, endpoint_standin.iso())
        self.assertEqual(ep.wait(lambda f: f["t"] == "queried" and f["opId"] == lost),
                         {"t": "queried", "opId": lost, "state": "not-received", "ledger": self.name()})
        ep.tombstone(lost)
        self.assertEqual(ep.wait(lambda f: f["t"] == "tombstoned" and f["opId"] == lost),
                         {"t": "tombstoned", "opId": lost, "ok": True, "ledger": self.name()})
        ep.tombstone(spawn["opId"])
        self.assertEqual(ep.wait(lambda f: f["t"] == "tombstoned" and f["opId"] == spawn["opId"]),
                         {"t": "tombstoned", "opId": spawn["opId"], "ok": False, "state": "refused",
                          "ledger": self.name(), **binding})
        late = ep.rpc("spawn", self.own.id, {"checkout": "/nowhere"}, opId=lost)
        self.assertEqual(self.result(ep, lost)[0]["outcome"]["error"]["code"], "tombstoned")
        self.assertEqual(self.result(ep, lost)[0]["nonce"], late["nonce"])


    def test_a_ledger_read_only_after_the_hello_is_named_then(self):
        """A ledger that cannot be read tells no name, on the hello or an
        answer; once it can, its name goes on its own, to an endpoint that
        takes the frame."""
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", rpc.LEDGER_FILE)
        with open(path, "w") as f:
            f.write('{"half-written": ')
        ep = self.endpoint(capabilities=["ledger-name"])
        self.uplink()
        self.assertNotIn("ledger", ep.wait(lambda f: f["t"] == "hello"))
        ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)   # welcomed
        ep.query("op-asked-too-early-01", endpoint_standin.iso())
        self.assertEqual(ep.wait(lambda f: f["t"] == "queried"),
                         {"t": "queried", "opId": "op-asked-too-early-01", "state": "unavailable"})
        os.replace(shutil.copy(self.repaired(), path + ".new"), path)
        ep.query("op-asked-again-000001", endpoint_standin.iso())
        named = ep.wait(lambda f: f["t"] == "ledger")
        self.assertEqual(named, {"t": "ledger", "name": self.name()})
        self.assertEqual(ep.wait(lambda f: f["t"] == "queried" and f["opId"] == "op-asked-again-000001")["ledger"],
                         self.name())

    def test_where_a_conversation_stands_goes_to_an_endpoint_that_takes_it(self):
        """The plane is told by the welcome whether its subscriptions say `conversation` (sminos_point)."""
        made, real = [], uplink.plane.Plane
        with mock.patch.object(uplink.plane, "Plane", side_effect=lambda *a, **k: made.append(real(*a, **k)) or made[-1]):
            for caps in ([], ["conversation"]):
                with self.subTest(caps=caps):
                    ep = self.endpoint(capabilities=caps)
                    stop = self.uplink()
                    ep.wait(lambda f: f["t"] == "hello" and f.get("project") == self.own.id)
                    self.assertEqual(made[-1].states, bool(caps))
                    stop()
                    ep.stop()

    def repaired(self):
        """An older daemon's ledger: entries, and no name."""
        path = os.path.join(os.environ["HOME"], "repaired.json")
        with open(path, "w") as f:
            json.dump({"op-kept-0000000001": {"project": self.own.id, "rpc": "spawn", "at": time.time(),
                                              "outcome": {"state": "done", "result": {}}, "acked": True}}, f)
        return path


class Raised(Machine):
    """#149 on RL10: a pending request's input past the session lane's bound
    goes up the endpoint's socket cut, marked `truncated`, on the connection
    it was raised on, and is decided from that draw remotely and here."""

    LAUNCH = "launch-raised-1"

    def setUp(self):
        super().setUp()
        self.hub_json()
        self.own = sminos.machine_project("org-1", "testhost")
        work = os.path.join(os.environ["HOME"], "work")
        os.makedirs(work)
        holder = subprocess.Popen(["sleep", "600"])
        self.addCleanup(lambda: (holder.kill(), holder.wait()))
        sminos.write_json(os.path.join(os.environ["HOME"], ".claude", "sessions", "%d.json" % holder.pid),
                          {"pid": holder.pid, "sessionId": S1, "cwd": work, "kind": "interactive", "name": "s1",
                           "nameSource": "derived", "status": "idle"})
        sminos.forget_caches()
        sminos.reconcile(self.own)
        self.child = subprocess.Popen([sys.executable, "-B", str(SCRIPTS / "sminos.py"), "bridge", "--session", S1,
                                       "--launch=" + self.LAUNCH], stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(lambda: (self.child.terminate(), self.child.wait(10)))
        hello = json.loads(self.child.stdout.readline())
        self.sock, self.nonce = hello["socket"], hello["nonce"]
        threading.Thread(target=lambda: [None for _ in self.child.stdout], daemon=True).start()
        self.post({"type": "session", "phase": "start", "session": S1, "cwd": work, "t": 0},
                  {"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": hello.get("seed") or {},
                   "t": 0})

    def post(self, *events):
        import sminos_bridge as bridge
        c = bridge._UnixConnection(self.sock, 30)
        try:
            c.request("POST", "/events", body=json.dumps(list(events)).encode(),
                      headers={"content-type": "application/json", bridge.NONCE_HEADER: self.nonce})
            self.assertEqual(c.getresponse().status, 204)
        finally:
            c.close()

    def raise_(self, rid, tool_input):
        self.post({"type": "raised", "request": rid, "tool": "Write", "input": tool_input, "agentId": None,
                   "t": int(time.time() * 1000)})

    def settle(self, rid, outcome, by):
        self.post({"type": "settled", "request": rid, "winner": by, "outcome": outcome, "by": by,
                   "t": int(time.time() * 1000)})

    def decision(self, rid):
        import sminos_bridge as bridge
        return bridge.request(self.sock, "GET", "/requests/%s/wait?ms=10000" % rid)

    @staticmethod
    def raised(ep, rid):
        """The input and marker of the request as the endpoint got it: a raise, or the complete set."""
        for f in reversed(ep.frames()):
            bodies = [f["message"]["body"]] if f["t"] == "session" and f["message"]["kind"] == "raised" else \
                f.get("raised", []) if f["t"] == "pending" else []
            for b in bodies:
                if b.get("request") == rid:
                    return b
        return None

    def test_a_raise_past_the_lanes_bound_keeps_the_socket_and_is_decided_from_its_draw(self):
        ep = self.endpoint(policy={"read_only": False, "ceiling": "default"})
        self.uplink()
        # The welcome cuts the machine over; the session's join waited for it, and a standalone uplink reconciles
        # nothing (the events spec's E1, M4): reconciled here as `daemon run` would.
        wait_for(lambda: self.identity())
        sminos.forget_caches()
        sminos.reconcile(self.own)
        ep.wait(lambda f: f["t"] == "member" and f.get("session") == S1 and f.get("launch") == self.LAUNCH)
        whole = {"file_path": "/w/huge", "content": "y" * (17 << 20)}
        for rid in ("toolu_huge1", "toolu_huge2"):
            self.raise_(rid, whole)
        bodies = [wait_for(lambda rid=rid: self.raised(ep, rid)) for rid in ("toolu_huge1", "toolu_huge2")]
        for body in bodies:
            self.assertIsNotNone(body, "the raise reached the endpoint")
            self.assertEqual((body["input"], body["truncated"]), ({"file_path": "/w/huge", "content": "y" * 1024},
                                                                  True))
            self.assertNotIn("mac", body, "a draft on RL10")
        self.assertEqual(ep.state()["conns"], 1, "on the connection it was raised on")
        digest = {"session": S1, "request": "toolu_huge1", "tool": "Write",
                  "input_sha256": requests.codes.input_sha256(bodies[0]["input"])}
        member = "4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9c"
        op = ep.rpc("decide", self.own.id, {"session": S1, "decision": "allow", "digest": digest}, member=member)
        ep.wait_until(lambda: any(f.get("opId") == op["opId"] for f in ep.frames("rpc-result")))
        result = next(f for f in ep.frames("rpc-result") if f.get("opId") == op["opId"])
        self.assertEqual(result["outcome"], {"state": "done", "result": {}})
        status, got = self.decision("toolu_huge1")
        self.assertEqual((status, got["decision"]["behavior"], got["by"]), (200, "allow", member))
        self.settle("toolu_huge1", "allow", member)
        local = subprocess.Popen([sys.executable, "-B", str(SCRIPTS / "sminos.py"), "decide", S1, "toolu_huge2",
                                  "deny"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        status, got = self.decision("toolu_huge2")
        self.assertEqual((status, got["decision"]["behavior"], got["by"]), (200, "deny", "cli"))
        self.settle("toolu_huge2", "deny", "cli")
        self.assertEqual(local.wait(30), 0, local.communicate()[1])
        self.assertEqual(ep.state()["conns"], 1, "the socket never dropped")


def tearDownModule():
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
