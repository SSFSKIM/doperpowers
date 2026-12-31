"""A host that sessions move to and from (devcloudlib/macs.py): the profile's macs.toml, and what the boot makes of it, held
against the ssh that reads it. In temporary folders, as the user the tests run as."""
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import _path  # noqa: F401
from devcloudlib import descriptor, ledger, macs, proc, profile, steps

PROC_RUN = proc.run
GOOD = """\
[[mac]]
names = ["desk", "desk-1"]
address = "100.64.0.7"
host_key = "ssh-ed25519 AAAAC3NzaDeskHostKey root@desk"

[[mac]]
names = ["book"]
address = "book.example.ts.net"
host_key = "ssh-ed25519 AAAAC3NzaBookHostKey"
port = 2222
"""


class Folder(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="devcloud-macs-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)


class ReadTest(Folder):
    def read(self, text):
        (self.dir / "macs.toml").write_text(text)
        return macs.read(self.dir)

    def test_the_macs_in_their_order(self):
        self.assertEqual(macs.read(self.dir), ())
        self.assertEqual(self.read(GOOD), (
            macs.Mac(("desk", "desk-1"), "100.64.0.7", "ssh-ed25519 AAAAC3NzaDeskHostKey"),
            macs.Mac(("book",), "book.example.ts.net", "ssh-ed25519 AAAAC3NzaBookHostKey", 2222)))

    def test_what_is_wrong_is_said_and_never_guessed(self):
        for wrong, said in ((GOOD.replace("host_key", "hostkey", 1), "names, address and host_key"),
                            (GOOD.replace('["book"]', '["b k"]'), "names is a list"),
                            (GOOD.replace('["book"]', '["-oProxyCommand=x"]'), "names is a list"),
                            (GOOD.replace('["book"]', "[]"), "names is a list"),
                            (GOOD.replace('["book"]', '["desk"]'), "desk is another Mac's"),
                            (GOOD.replace("100.64.0.7", "100.64.0.7\\n  ProxyCommand x"), "address is not one"),
                            (GOOD.replace("ssh-ed25519 AAAAC3NzaBookHostKey", "SHA256:fingerprint"), "not a public key's line"),
                            (GOOD.replace("AAAAC3NzaDeskHostKey", "AAAA\\nevil"), "not a public key's line"),
                            (GOOD.replace("2222", '"22 -o x"'), "port is not one"), (GOOD.replace("2222", "0"), "port is not one"),
                            (GOOD.replace("2222", "true"), "port is not one"),
                            ("[mac]\nnames = []\n", "[[mac]] entries"), ("", "[[mac]] entries"), ("x", "does not parse")):
            with self.subTest(said=said), self.assertRaises(ValueError) as caught:
                self.read(wrong)
            self.assertIn(said, str(caught.exception))


class SeatTest(Folder):
    def setUp(self):
        super().setUp()
        self.user = proc.User("dev", os.getuid(), os.getgid(), self.dir / "home")
        self.user.home.mkdir()
        logs, proc.LOG_DIR = proc.LOG_DIR, self.dir / "log"
        self.addCleanup(setattr, proc, "LOG_DIR", logs)
        (self.dir / "macs.toml").write_text(GOOD)
        # The machine the tests run on keeps its TCP: `sysctl` is only noted, and answers as `takes` says.
        self.asked, self.takes = [], True
        run = mock.patch.object(proc, "run", side_effect=self.run_but_sysctl)
        run.start()
        self.addCleanup(run.stop)

    def run_but_sysctl(self, argv, **kw):
        if argv[0] != "sysctl":
            return PROC_RUN(argv, **kw)
        self.asked.append(argv)
        if not self.takes:
            raise proc.StepError("sysctl exited 1")

    def seat(self):
        return macs.seat(self.user, "dc-a-0001", macs.read(self.dir), config=self.dir / "etc/macs.conf",
                         known=self.dir / "etc/known", private_tmp=self.dir / "private/tmp", ledger_path=self.dir / "ledger",
                         sysctl=self.dir / "etc/sysctl.conf")

    def ssh(self, name):
        said = subprocess.run(["ssh", "-G", "-F", str(self.dir / "etc/macs.conf"), name], capture_output=True, text=True,
                              check=True).stdout
        return dict(line.split(" ", 1) for line in said.splitlines() if " " in line)

    def test_ssh_finds_each_mac_by_each_name_with_its_host_key_and_this_hosts_own(self):
        self.assertEqual(self.seat(), "the Macs desk, book by ssh with this host's own key")
        for name, address in (("desk", "100.64.0.7"), ("desk-1", "100.64.0.7"), ("100.64.0.7", "100.64.0.7"),
                              ("book", "book.example.ts.net"), ("book.example.ts.net", "book.example.ts.net")):
            with self.subTest(name=name):
                got = self.ssh(name)
                self.assertEqual((got["hostname"], got["port"]), (address, "22" if address == "100.64.0.7" else "2222"))
                self.assertEqual((got["identityfile"], got["identitiesonly"]), ("~/.ssh/devcloud_macs", "yes"))
                self.assertEqual((got["controlmaster"], got["controlpersist"], got["serveraliveinterval"]), ("auto", "600", "30"))
                self.assertIn("/.ssh/devcloud-", got["controlpath"])
                found = subprocess.run(["ssh-keygen", "-F", got["hostkeyalias"], "-f", got["globalknownhostsfile"]],
                                       capture_output=True, text=True).stdout
                self.assertIn("AAAAC3NzaDeskHostKey" if address == "100.64.0.7" else "AAAAC3NzaBookHostKey", found)
        self.assertNotIn("devcloud", self.ssh("elsewhere")["identityfile"])
        self.assertNotIn("controlpath", self.ssh("elsewhere"))

    def test_the_key_is_made_once_and_is_in_the_ledger(self):
        self.seat()
        key = self.user.home / ".ssh/devcloud_macs"
        first, public = key.read_bytes(), key.with_name("devcloud_macs.pub")
        self.assertEqual((key.stat().st_mode & 0o777, key.parent.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(ledger.entries(self.dir / "ledger"), [str(key)])
        self.assertTrue(public.read_text().endswith(" dc-a-0001\n"))
        word = public.read_text().split()[1]
        for harm in (public.unlink, lambda: public.write_text(""), lambda: public.write_text("ssh-ed25519 AAAAanother's\n")):
            harm()                          # a run cut short between the two files, or another key's half in its place
            self.seat()
            self.assertEqual((key.read_bytes(), public.read_text().split()[1]), (first, word))

    def test_it_sends_with_bbr_and_is_seated_where_the_kernel_does_not_take_it(self):
        for self.takes in (True, False):
            self.assertIn("the Macs desk", self.seat())
        self.assertEqual([["sysctl", "-q", "-p", str(self.dir / "etc/sysctl.conf")]] * 2, self.asked)
        self.assertIn("bbr", (self.dir / "etc/sysctl.conf").read_text())

    def test_the_macs_name_for_tmp_is_made_and_one_that_is_there_stays(self):
        self.seat()
        self.assertEqual(os.readlink(self.dir / "private/tmp"), "/tmp")
        (self.dir / "private/tmp").unlink()
        (self.dir / "private/tmp").mkdir()
        self.seat()
        self.assertFalse((self.dir / "private/tmp").is_symlink())


class ShellTest(unittest.TestCase):
    """The Macs' settings name a shell by a path that Linux lacks."""
    HERE = {"/usr/bin/bash", "/usr/bin/zsh"}

    def which(self, name, path=None):
        tries = [name] if "/" in name else [f"/usr/bin/{name}"]
        return next((t for t in tries if t in self.HERE), None)

    def shell(self, settings, managed=None):
        return steps.shell_here(settings, managed or {}, which=self.which)

    def test_the_same_shell_at_its_place_here(self):
        brew = {"env": {"CLAUDE_CODE_SHELL": "/opt/homebrew/bin/bash"}}
        self.assertEqual(self.shell(brew), {"CLAUDE_CODE_SHELL": "/usr/bin/bash"})
        self.assertEqual(self.shell({}, brew), {"CLAUDE_CODE_SHELL": "/usr/bin/bash"})

    def test_nothing_where_the_settings_name_none_or_one_that_is_here_or_one_that_nothing_here_is(self):
        self.assertEqual(self.shell({}), {})
        self.assertEqual(self.shell({"env": {"CLAUDE_CODE_SHELL": "/usr/bin/zsh"}}), {})
        self.assertEqual(self.shell({"env": {"CLAUDE_CODE_SHELL": "/opt/homebrew/bin/fish"}}), {})
        self.assertEqual(self.shell({"env": {"CLAUDE_CODE_SHELL": "/opt/homebrew/bin/bash"}},
                                    {"env": {"CLAUDE_CODE_SHELL": "/usr/bin/zsh"}}), {})

    def test_the_managed_settings_get_it_beside_their_own(self):
        given = profile.Profile(pathlib.Path("/x"), b'{"env": {"A": "1"}, "prependPlugins": []}', {}, [], None)
        self.assertEqual(json.loads(given.host_settings(None, {"CLAUDE_CODE_SHELL": "/usr/bin/bash"})),
                         {"env": {"A": "1", "CLAUDE_CODE_SHELL": "/usr/bin/bash"}, "prependPlugins": []})
        for none in (None, {}):
            self.assertEqual(given.host_settings(None, none), given.managed_settings)


class DescriptorTest(unittest.TestCase):
    TEXT = ("DEVCLOUD_NAME=dc-a-0001\nDEVCLOUD_KIND=vm\nDEVCLOUD_ROLE={role}\nDEVCLOUD_TAILSCALE=none\n"
            "DEVCLOUD_SEED=gce-metadata\nDEVCLOUD_SM_PROJECT=p\nDEVCLOUD_CONFIG_REPO=https://example.com/c.git\n"
            "DEVCLOUD_CONFIG_TOKEN_SECRET=t\n")

    def test_only_a_persistent_host_that_says_so(self):
        text = self.TEXT.format(role="persistent")
        self.assertIsNone(descriptor.parse(text).moves)
        self.assertEqual(descriptor.parse(text + f"DEVCLOUD_MOVES={'0a' * 16}\n").moves, "0a" * 16)
        for wrong in (text + "DEVCLOUD_MOVES=1\n", self.TEXT.format(role="sandbox") + f"DEVCLOUD_MOVES={'0a' * 16}\n"):
            with self.assertRaises(descriptor.DescriptorError):
                descriptor.parse(wrong)


if __name__ == "__main__":
    unittest.main()
