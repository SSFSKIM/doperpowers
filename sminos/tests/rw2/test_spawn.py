"""Paired peer/open setup, against private synthetic checkouts and Unix sockets only."""
import concurrent.futures
import contextlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import peer

HERE = Path(__file__).resolve().parent


def command(profile, *args):
    return subprocess.run([sys.executable, "-IB", str(HERE / "spawn.py"), *args], env=profile.env,
                          cwd=profile.repo, capture_output=True, timeout=25)


class Scratch(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp"))).resolve()

    def machine(self, name, remote=False):
        profile = peer.Profile(self.root, name, None, remote)
        self.stack.callback(profile.call, "cleanup")
        return profile


class Attachment(Scratch):
    def test_reply_delay_does_not_put_the_launch_answer_after_the_seed(self):
        local = self.machine("mac-a")
        caller = local.call("spawn", remote=False, alias="caller", task="caller")["sid"]
        (local.engine / "reply-delay").write_text("1.5")
        result = command(local, "spawn", caller)
        self.assertEqual(result.returncode, 0, result.stderr)
        sid = json.loads(result.stdout)["engine"]
        path, = (local.home / ".claude/projects").glob("*/" + sid + ".jsonl")
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        self.assertEqual([row["type"] for row in rows], ["user", "assistant"])
        self.assertEqual(rows[1]["message"]["content"][0]["text"],
                         "reply to " + rows[0]["message"]["content"][:60])

    def test_wrong_alias_or_unverified_inbox_cannot_register_config(self):
        local = self.machine("mac-a")
        child = local.call("spawn", remote=False, alias="child", task="Synthetic open.")["sid"]
        registration = local.home / "sm/config-dirs" / (child + ".json")
        config = local.home / "other-config"
        local.env["CLAUDE_CONFIG_DIR"] = str(config)
        (local.home / ".claude").rename(config)
        self.assertNotEqual(command(local, "attach", child, "wrong").returncode, 0)
        self.assertFalse(registration.exists())
        (config / "sessions").rename(config / "unlisted")
        self.assertNotEqual(command(local, "attach", child, "child").returncode, 0)
        self.assertFalse(registration.exists())
        (config / "unlisted").rename(config / "sessions")
        result = command(local, "attach", child, "child")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(registration.read_bytes())["configDir"], str(config))


def bind_profile(profile, endpoint="standin"):
    descriptor = Path(profile.env["SMINOS_RL10"])
    info = json.loads(descriptor.read_bytes())
    profile.env.update(RW2_SOCKET=info["socket"], RW2_ROOT=str(profile.home))
    version = descriptor.stat().st_mtime_ns
    (profile.home / "connected").write_text(json.dumps(dict(connection="the-link", version=version,
                                                           pid=info["pid"], build=info["build"])))
    identity = json.loads((profile.home / "sm/daemon/identity.json").read_bytes())
    from peer_guard import bind
    bind(profile.home, identity, version, "proj-alpha", endpoint, profile.env, "owner")


def publish(profile, caller):
    (profile.home / ("member-" + caller)).write_text("the-link")


class Paired(Scratch):
    def setUp(self):
        super().setUp()
        barrier = "5" * 32 + ":peer/spawn:macos/relay/quick#0"
        self.rig = peer.Rig(peer.trial(barrier)[0], barrier, 0)
        self.rig.sender = self.sender = self.machine("mac-a", True)
        self.rig.target = self.target = self.machine("mac-b", True)
        self.rig.listen(self.root, self.stack)
        self.caller = self.sender.call("spawn", remote=False, alias="caller", task="caller")["sid"]
        self.rig.mirror(self.sender, self.target, self.caller)
        self.args = ["on", self.caller, "mac-b", peer.TARGET, str(self.target.repo), "proj-alpha"]
        self.directory = peer.org(True, str(self.target.repo))
        self.sender.call("project", remote=True, org=self.directory)
        bind_profile(self.sender, "real")
        publish(self.sender, self.caller)
        self.listing = dict(org="org-1", machine=peer.CALLER, session=self.caller,
                            fields=dict(project="proj-alpha", lane="A", owners=["owner"]))
        self.list()

    def list(self):
        tmp = self.sender.home / "listings.tmp"
        tmp.write_text(json.dumps({self.caller: {"record": {"body": self.listing}}}))
        tmp.replace(self.sender.home / "listings.json")

    def test_waits_for_the_exact_caller_at_the_endpoint_before_the_only_rpc(self):
        self.listing["fields"]["owners"] = ["not-the-owner"]
        self.list()
        started = threading.Event()
        original = self.target.call

        def counted(verb, **fields):
            if verb == "rpc":
                started.set()
            return original(verb, **fields)

        self.target.call = counted
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(command, self.sender, *self.args)
            early = started.wait(4)
            self.listing["fields"]["owners"] = ["owner"]
            self.list()
            result = future.result()
        self.assertFalse(early)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.target.engine / "launches").read_text(), "1")

    def test_changed_checkout_does_not_reach_the_rpc(self):
        self.directory["machines"][1]["checkouts"][0]["id"] = "proj-beta"
        self.sender.call("project", remote=True, org=self.directory)
        result = command(self.sender, *self.args)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.target.engine / "launches").exists())

    def test_changed_welcome_does_not_reach_the_rpc(self):
        original = peer.line

        def welcome(frame):
            if frame.get("t") == "peer-welcome":
                frame = dict(frame, ref="ref_other_0000000000001")
            return original(frame)

        with patch.object(peer, "line", welcome):
            result = command(self.sender, *self.args)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.target.engine / "launches").exists())

    def test_seat_replaced_while_checking_the_live_target_cannot_attach(self):
        child = self.sender.call("spawn", remote=False, alias="child", task="Synthetic open.")["sid"]
        seat = self.sender.home / "sm" / (child + ".json")
        original = peer.line

        def replace(frame):
            if frame.get("t") == "peer-welcome":
                seat.write_text(json.dumps({**json.loads(seat.read_bytes()), "current": ""}))
            return original(frame)

        with patch.object(peer, "line", replace):
            self.assertNotEqual(command(self.sender, "attach", child, "child").returncode, 0)
        self.assertEqual(json.loads(seat.read_bytes())["current"], "")

    def test_changed_enrollment_or_generation_cannot_attach(self):
        child = self.sender.call("spawn", remote=False, alias="child", task="Synthetic open.")["sid"]
        identity = self.sender.home / "sm/daemon/identity.json"
        old = identity.read_bytes()
        for key in ("org", "ref"):
            with self.subTest(key=key):
                identity.write_text(json.dumps({**json.loads(old), key: "another"}))
                self.assertNotEqual(command(self.sender, "attach", child, "child").returncode, 0)
        identity.write_bytes(old)
        (self.sender.home / "connected").unlink()
        self.assertNotEqual(command(self.sender, "attach", child, "child").returncode, 0)


class Target(Scratch):
    def test_target_must_recheck_the_checkout_project_at_launch(self):
        machine = self.machine("mac-b", True)
        work = machine.home / "work"
        machine.repo.rename(work)
        machine.repo = work
        machine.env["SMINOS_CHECKOUTS_DIR"] = str(machine.home)
        # Both projects are active, and the explicit path is still safe and carried.
        directory = peer.org(True, str(work))
        directory["projects"].append(dict(id="proj-beta", name="beta", kind="hub", retired=False))
        machine.call("project", remote=True, org=directory)
        descriptor = machine.home / "rl10.json"
        descriptor.write_text(json.dumps(dict(pid=123, build="endpoint-standin", socket=str(machine.home / "rl10.sock"))))
        machine.env["SMINOS_RL10"] = str(descriptor)
        bind_profile(machine)
        payload = dict(op="synthetic-op", args=dict(task="Synthetic open.", cwd=str(work),
                                                    alias="probe", permission_mode="default"))

        def execute():
            proc = subprocess.run([sys.executable, "-IB", str(HERE / "peer_launch.py"), "--exec-spawn"],
                                  env=machine.env, cwd=work, input=peer.line(payload), capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)

        smns = work / ".smns"
        alpha = smns.read_bytes()
        smns.write_text(json.dumps(dict(project="proj-beta", name="beta", hub=peer.HUB)))
        self.assertFalse(execute()["ok"])
        self.assertFalse((machine.engine / "launches").exists())
        smns.write_bytes(alpha)
        self.assertTrue(execute()["ok"])
        self.assertEqual((machine.engine / "launches").read_text(), "1")


if __name__ == "__main__":
    unittest.main()
