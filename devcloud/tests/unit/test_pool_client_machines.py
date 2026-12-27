"""`up`, `down`, `pool profile` and `pool sweep` (pool/client/machines.py), and what `top` says of machines that come and go."""

import contextlib
import io
import os
import pathlib
import sqlite3
import tempfile
import types
import unittest
from unittest import mock

import _path  # noqa: F401
from pool import wire
from pool.client import cli, machines, show
from pool.client.common import ClientError
from pool.coord.cloud import Seen

NOW = 1_000_000.0
PROFILE = """
ssh_keys = ["ssh-ed25519 K"]
tailnet_secret = "net"
[[account]]
name = "a"
provider = "gce"
secret = "key"
vars = {project = "example"}
[[kind]]
name = "big"
account = "a"
type = "t"
places = ["here"]
cores = 48
gb = 188
projects = ["example/p"]
idle = "20m"
setup = "setup.sh"
"""


class Link:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def call(self, method, path, body=None, **_):
        self.asked.append((method, path, body))
        return self.answers.pop(0) if self.answers else {}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.at = pathlib.Path(folder.name)
        world = types.SimpleNamespace(paths=types.SimpleNamespace(profile=self.at), secrets=types.SimpleNamespace(access=lambda name: f"<{name}>\n"))
        for patch in (mock.patch.object(machines, "_driver", lambda: world), mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.at))):
            patch.start()
            self.addCleanup(patch.stop)

    def run_it(self, what, link, *argv):
        args = cli.parser().parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = what(link, args)
        return code, out.getvalue(), err.getvalue()


class Profile(Case):
    def test_secrets_and_scripts_are_looked_up_and_durations_are_seconds(self):
        (self.at / "pool.toml").write_text(PROFILE)
        (self.at / "setup.sh").write_text("#!/bin/sh\n")
        link = Link({"accounts": ["a"], "kinds": ["big"]})
        _, out, _ = self.run_it(machines.profile, link, "pool", "profile")
        self.assertEqual(out, "the pool may use a and make: big\n")
        [(_, path, sent)] = link.asked
        self.assertEqual((path, sent["tailnet"], sent["accounts"]), ("/v1/profile", "<net>", [
            {"name": "a", "provider": "gce", "secret": "<key>", "vars": {"project": "example"}}]))
        self.assertEqual((sent["kinds"][0]["idle"], sent["kinds"][0]["setup"]), (1200, "#!/bin/sh\n"))

    def test_what_is_missing_is_named(self):
        with self.assertRaisesRegex(ClientError, "there is no .*pool.toml"):
            machines._profile()
        (self.at / "pool.toml").write_text(PROFILE.replace('provider = "gce"\n', ""))
        with self.assertRaisesRegex(ClientError, "'provider' is missing"):
            machines._profile()


class UpAndDown(Case):
    def test_they_ask_the_coordinator(self):
        link = Link({"name": "dcp-big-7"})
        self.assertIn("dcp-big-7 is starting", self.run_it(machines.up, link, "up", "--kind", "big")[1])
        self.assertEqual(link.asked[0][:2], ("POST", "/v1/kinds/big/up"))
        link = Link()
        self.assertIn("deleted as soon as", self.run_it(machines.down, link, "down", "m", "--delete")[1])
        self.assertEqual((link.asked[0][1], link.asked[0][2]["how"]), ("/v1/machines/m/down", "delete"))
        with self.assertRaisesRegex(ClientError, "name a machine"):
            self.run_it(machines.up, link, "up")

    def test_waiting_ends_with_the_reason_when_it_fails(self):
        link = Link({"name": "m"}, {"machines": [{"name": "m", "state": "gone"}], "changes": [
            {"machine": "m", "state": "failed", "error": "quota: none left"}]})
        with self.assertRaisesRegex(ClientError, "quota: none left"):
            self.run_it(machines.up, link, "up", "--kind", "big", "--wait", "5m")


class Top(Case):
    def test_machines_that_come_and_go(self):
        facts = {"cores": 48, "gb": 188.1, "gpus": []}
        pool = {"now": NOW, "copied": NOW, "machines": [
            {"name": "a", "state": "open", "facts": facts, "now": {}, "heard": NOW - 9000, "power": {"is": "off", "since": NOW - 9000}},
            {"name": "b", "state": "open", "facts": {}, "now": {}, "heard": None, "power": {"is": "starting", "since": NOW - 60}}],
            "changes": [{"machine": "b", "what": "create", "state": "open", "why": "for job 4", "error": "no answer"}], "jobs": [],
            "kinds": [{"name": "big", "paused_until": NOW + 600, "error": "quota: none left"}, {"name": "ok", "paused_until": None}]}
        out = self.run_it(show.top, Link(pool), "top")[1]
        self.assertRegex(out, r"(?m)^a +off since \S+.* 48 cores +188 GB$")
        self.assertRegex(out, r"(?m)^b +starting since ")
        self.assertIn("b starts for job 4; so far: no answer", out)
        self.assertRegex(out, r"no more big until .*: quota: none left")
        self.assertNotIn("ok", out)


class Sweep(Case):
    def setUp(self):
        super().setUp()
        (self.at / "pool.toml").write_text(PROFILE)
        (self.at / "setup.sh").write_text("")
        self.pool = "p" + wire.digest("signing")[:12]
        self.there, self.deleted = [], []
        self.copy(NOW)

    def copy(self, copied, known=("dcp-big-1",), recovering=False):
        path = machines.place()
        path.mkdir(exist_ok=True)
        (path / "record.sqlite").unlink(missing_ok=True)
        with contextlib.closing(sqlite3.connect(path / "record.sqlite")) as db, db:
            db.executescript("CREATE TABLE meta(signing_key, copied); CREATE TABLE machines(name, waiting); CREATE TABLE due_accounts(account);")
            db.execute("INSERT INTO meta VALUES('signing',?)", (copied,))
            db.executemany("INSERT INTO machines VALUES(?,?)", [(name, recovering) for name in known])

    def machine(self, name, made, **labels):
        self.there.append(Seen(name, "here", "on", {"devcloud-pool": self.pool, "devcloud-role": "worker"} | labels, made, made, True, "t", None))

    def sweep(self, now):
        cloud = types.SimpleNamespace(list=lambda label, value: [m for m in self.there if m.labels.get(label) == value],
                                      delete=lambda name, place: self.deleted.append(name))
        args = cli.parser().parse_args(["pool", "sweep"])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = machines.sweep(None, args, lambda *a: cloud, now)
        return code, err.getvalue()

    def test_only_what_is_proven_and_seen_twice_is_deleted(self):
        self.machine("dcp-big-1", NOW - 9000)
        self.machine("dcp-big-2", NOW - 9000)
        self.machine("dcp-big-3", NOW - 100)                                # the copy may be too old for it
        self.machine("coordinator", NOW - 9000, **{"devcloud-role": "coordinator"})
        self.machine("another", NOW - 9000, **{"devcloud-pool": "other"})
        _, said = self.sweep(NOW + 1)
        self.assertEqual(self.deleted, [])
        self.assertIn("dcp-big-3, made", said)
        self.sweep(NOW + 300)
        self.assertEqual(self.deleted, [])
        self.sweep(NOW + 700)
        self.assertEqual(self.deleted, ["dcp-big-2"])

    def test_a_recovering_copy_proves_nothing(self):
        self.machine("dcp-big-2", NOW - 9000)
        self.copy(NOW, recovering=True)
        for at in (1, 700, 1400):
            self.sweep(NOW + at)
        self.assertEqual(self.deleted, [])


if __name__ == "__main__":
    unittest.main()
