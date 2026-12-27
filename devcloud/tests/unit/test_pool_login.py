"""A login by hand by the pool's own way, end to end: the coordinator signs, the runner's line lets in, and an sshd decides."""

import getpass
import pathlib
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from unittest import mock

import _path  # noqa: F401
from pool.client import login as client
from pool.client.link import Link
from pool.runner import login as runner
from test_pool_coord_http import TestRequests

SSHD = shutil.which("sshd", path="/usr/sbin:/usr/local/sbin:/opt/homebrew/sbin")


class TestLogin(TestRequests):
    def setUp(self):
        super().setUp()
        self.home = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.base = self.home / runner.BASE
        self.base.mkdir(parents=True)
        self.sshd_at = self.home / "etc"
        self.sshd_at.mkdir()
        self.host_key = self.sshd_at / "ssh_host_ed25519_key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.host_key], check=True)
        cache = mock.patch.object(client, "cache", lambda: self.home / "a cache")
        cache.start()
        self.addCleanup(cache.stop)

    def admit(self, principal="one/store", base=None):
        ca = self.store.wait("one", "boot/store")["login_ca"]
        return runner.admit(ca, principal, base or self.base, self.home, self.sshd_at)

    def tell(self, way):
        m = self.store.machines()[0]
        self.report(facts=dict(m["facts"], serve="http://127.0.0.1:1", login=way))

    def words(self, name="one"):
        """What `devcloud ssh` would run."""
        with mock.patch.object(client.os, "execvp") as ran, Link(self.url, self.token) as link:
            client.shell(link, name, ["echo", "let in"])
        return ran.call_args[0][1]

    def sshd(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        config = self.home / "sshd_config"
        config.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {self.host_key}\nAuthorizedKeysFile {self.home / runner.FILE}\n"
                          "PasswordAuthentication no\nKbdInteractiveAuthentication no\nUsePAM no\nStrictModes no\nPidFile none\n")
        server = subprocess.Popen([SSHD, "-D", "-e", "-f", config], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                return port
            except OSError:
                time.sleep(.05)
        self.skipTest("sshd doesn't start here")

    @unittest.skipUnless(SSHD, "no sshd here")
    def test_a_host_gets_in_where_it_was_signed_for_and_nowhere_else(self):
        way = self.admit()
        self.assertEqual(way["user"], getpass.getuser())
        self.assertEqual((self.home / runner.FILE).stat().st_mode & 0o777, 0o600)
        self.tell(way)
        port = self.sshd()
        with mock.patch.object(client, "PORT", port):
            words = self.words()

        def go():
            return subprocess.run([words[0], "-p", str(port), "-o", "IdentityAgent=none", "-o", "BatchMode=yes", *words[1:]],
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL)
        done = go()
        self.assertEqual((done.returncode, done.stdout), (0, "let in\n"), done.stderr)
        # The same signature on another machine, and on one that had the name before.
        for principal in ("two/store", "one/earlier"):
            self.admit(principal)
            self.assertEqual(go().returncode, 255)
        # A machine that is not the one the coordinator knows by this name.
        self.admit()
        self.assertEqual(go().returncode, 0)
        other = self.home / "other"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
        known = self.home / "a cache/login/one.known"
        known.write_text("one " + other.with_suffix(".pub").read_text())
        self.assertEqual(go().returncode, 255)

    def test_where_the_pool_has_no_way_the_persons_own_is_taken(self):
        self.store.machine({"ssh": "dev@one.example"}, "one")
        own = ["ssh", "--", "dev@one.example", "echo 'let in'"]
        self.assertEqual(self.words(), own)         # a runner that lets nobody in
        self.tell(self.admit())
        with mock.patch.object(client, "reach", side_effect=OSError):
            self.assertEqual(self.words(), own)     # an address that isn't reached from here
        with mock.patch.object(client, "reach"):
            self.assertIn("HostKeyAlias=one", self.words())
            self.server.logins.key.unlink()         # a coordinator that can't sign
            self.assertEqual(self.words(), own)

    def test_what_else_is_in_the_file_stays(self):
        file, mine = self.home / runner.FILE, b"ssh-ed25519 AAAA \xff me\n"
        file.parent.mkdir()
        file.write_bytes(mine)
        self.assertTrue(self.admit("one/earlier") and self.admit())
        self.assertEqual((file.read_bytes()[:len(mine)], file.read_bytes().count(b"cert-authority")), (mine, 1))
        with file.open("ab") as f:
            f.write(b"ssh-ed25519 BBBB later\n")
        self.admit()
        runner.forget(self.base, self.home)
        self.assertEqual(file.read_bytes(), mine + b"ssh-ed25519 BBBB later\n")
        file.unlink()
        self.assertIsNone(self.admit(base=self.home / "a test's runner"))
        self.assertFalse(file.exists())
        self.admit()
        runner.forget(self.base, self.home)
        self.assertFalse(file.exists())

    def test_an_sshd_that_reads_other_files(self):
        at = self.sshd_at / "sshd_config.d"
        at.mkdir()
        for text, works in (("#AuthorizedKeysFile .ssh/authorized_keys\n", True), ("AuthorizedKeysFile .ssh/authorized_keys\n", False),
                            ("authorizedkeysfile=.ssh/authorized_keys .ssh/authorized_keys2\n", True)):
            (at / "10-own.conf").write_text(text)
            self.assertEqual(bool(self.admit()), works, text)

    def test_only_a_key_is_signed(self):
        self.tell(self.admit())
        with Link(self.url, self.token) as link:
            for key in ("", "ssh-ed25519 nonsense", "ssh-rsa AAAA", "ssh-ed25519 AAAA\nssh-ed25519 BBBB"):
                with self.assertRaises(client.ClientError):
                    link.call("POST", "/v1/machines/one/login", {"key": key})

    def test_the_signer_stays_through_a_restart(self):
        self.assertEqual(type(self.server.logins)(self.store).key.read_text(), self.server.logins.key.read_text())
        self.assertEqual(self.server.logins.key.stat().st_mode & 0o777, 0o600)


for name in [n for n in dir(TestRequests) if n.startswith("test_")]:      # its fixture alone is wanted here
    setattr(TestLogin, name, None)
del TestRequests

if __name__ == "__main__":
    unittest.main()
