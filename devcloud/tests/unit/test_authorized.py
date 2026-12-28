"""devcloud's lines in a Mac's authorized_keys (driver/authorized.py): the file is the person's, so whatever happens to a
change, every byte that is not devcloud's stays, and the file is whole at any moment. Always in a temporary home."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import _path  # noqa: F401
from driver import authorized

KEY = "AAAAC3NzaC1lZDI1NTE5AAAAI" + "MadeUpHostKey".ljust(43, "x")
KEY2 = "AAAAC3NzaC1lZDI1NTE5AAAAI" + "AnotherMadeUp".ljust(43, "y")
# What a person's file may hold: comments, options, a blank line, bytes that are no UTF-8, and lines that only look like
# devcloud's (switched off, given an option, another kind of key, the mark inside a comment).
THEIRS = (b"# my keys\n"
          b"ssh-ed25519 AAAAC3NzaPersonsOwnKey laptop\r\n"
          b"\n"
          b'command="echo hi",from="10.0.0.0/8" ssh-rsa AAAAB3Nza backup \xff\xfe\n'
          b'#from="100.64.0.0/10" ssh-ed25519 ' + KEY.encode() + b" devcloud-host:off@gce.77\n"
          b'no-pty,from="100.64.0.0/10" ssh-ed25519 ' + KEY.encode() + b" devcloud-host:edited@gce.77\n"
          b'from="100.64.0.0/10" ssh-ed25519 ' + KEY.encode() + b" devcloud-host:a@gce.77 and more\n"
          b"ssh-ed25519 AAAAC3NzaPersonsOther no-newline-at-the-end")


class Home(unittest.TestCase):
    def setUp(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="devcloud-authorized-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.file = self.home / ".ssh" / "authorized_keys"

    def write(self, data, mode=0o600):
        self.file.parent.mkdir(mode=0o700, exist_ok=True)
        self.file.write_bytes(data)
        self.file.chmod(mode)

    def run_(self, *args):
        """As macs.py runs it on another Mac: its text on standard input."""
        done = subprocess.run([sys.executable, "-I", "-", *args], input=pathlib.Path(authorized.__file__).read_bytes(),
                              capture_output=True, env={"HOME": str(self.home)})
        return done.returncode, json.loads(done.stdout)["hosts"] if done.stdout else done.stderr.decode()

    def beside(self):
        return sorted(p.name for p in self.file.parent.iterdir())


class LinesTest(Home):
    def test_a_line_comes_and_goes_and_every_other_byte_stays(self):
        self.write(THEIRS, mode=0o644)
        self.assertEqual(self.run_("list"), (0, []))
        written = self.file.stat().st_ino
        self.assertEqual(self.run_("add", "dc-a-0001@gce.77", KEY), (0, ["dc-a-0001@gce.77"]))
        self.assertNotEqual(self.file.stat().st_ino, written, "the file was written into, not replaced")
        self.assertEqual(self.run_("add", "dc-b-0002@gce.77", KEY2), (0, ["dc-a-0001@gce.77", "dc-b-0002@gce.77"]))
        self.assertEqual(self.file.read_bytes(), THEIRS + b"\n" + b"".join(
            f'from="100.64.0.0/10,fd7a:115c:a1e0::/48,127.0.0.1,::1" ssh-ed25519 {key} devcloud-host:{name}\n'.encode()
            for name, key in (("dc-a-0001@gce.77", KEY), ("dc-b-0002@gce.77", KEY2))))
        self.assertEqual(self.run_("drop", "dc-a-0001@gce.77", "dc-unknown@gce.77"), (0, ["dc-b-0002@gce.77"]))
        self.assertEqual(self.run_("drop", "dc-b-0002@gce.77"), (0, []))
        self.assertEqual(self.file.read_bytes(), THEIRS + b"\n")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)
        self.assertEqual(self.beside(), ["authorized_keys"])

    def test_ssh_reads_the_line_as_a_key(self):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.home / "k")], check=True)
        self.run_("add", "dc-a-0001@gce.77", (self.home / "k.pub").read_text().split()[1])
        said = subprocess.run(["ssh-keygen", "-l", "-f", str(self.file)], capture_output=True, text=True)
        self.assertIn("devcloud-host:dc-a-0001@gce.77 (ED25519)", said.stdout)

    def test_a_host_has_one_line_and_adding_it_again_writes_nothing(self):
        self.write(THEIRS)
        self.run_("add", "dc-a-0001@gce.77", KEY)
        before = self.file.stat().st_ino
        self.run_("add", "dc-a-0001@gce.77", KEY)
        self.assertEqual(self.file.stat().st_ino, before)
        self.run_("add", "dc-a-0001@gce.77", KEY2)
        data = self.file.read_bytes()
        self.assertEqual((data.count(b"devcloud-host:dc-a-0001@gce.77"), data.count(KEY2.encode())), (1, 1))

    def test_no_file_yet(self):
        self.assertEqual(self.run_("list"), (0, []))
        self.assertEqual(self.run_("drop", "dc-a-0001@gce.77"), (0, []))
        self.assertFalse(self.file.exists())
        self.assertEqual(self.run_("add", "dc-a-0001@gce.77", KEY), (0, ["dc-a-0001@gce.77"]))
        self.assertEqual((self.file.stat().st_mode & 0o777, self.file.parent.stat().st_mode & 0o777), (0o600, 0o700))

    def test_a_link_to_a_file_kept_elsewhere_stays_one(self):
        kept = self.home / "dotfiles-keys"
        kept.write_bytes(THEIRS)
        self.file.parent.mkdir()
        self.file.symlink_to(kept)
        self.run_("add", "dc-a-0001@gce.77", KEY)
        self.assertTrue(self.file.is_symlink())
        self.assertIn(b"devcloud-host:dc-a-0001@gce.77", kept.read_bytes())

    def test_what_is_no_host_or_no_key_is_refused_and_nothing_written(self):
        self.write(THEIRS)
        for args in (("add", "dc-a", KEY), ("add", "dc-a@gce", KEY), ("add", "a b@gce.77", KEY), ("add", "a\nb@gce.77", KEY), ("add", "dc-a@gce.77", KEY[:-1]), ("add", "dc-a@gce.77", KEY + "\nssh-rsa AAAA"),
                     ("add", "dc-a@gce.77"), ("drop",), ("drop", "*"), ("list", "x"), ("empty",), ()):
            with self.subTest(args=args):
                self.assertEqual(self.run_(*args)[0], 2)
        self.assertEqual(self.file.read_bytes(), THEIRS)


class HarmTest(Home):
    def test_a_disk_that_fills_leaves_the_file_as_it_was(self):
        self.write(THEIRS)
        with mock.patch.object(authorized.os, "fsync", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                authorized.main(["add", "dc-a-0001@gce.77", KEY], home=str(self.home))
        self.assertEqual(self.file.read_bytes(), THEIRS)
        self.assertEqual(self.beside(), ["authorized_keys"])

    def test_a_change_made_meanwhile_is_kept(self):
        self.write(THEIRS)
        late = [b"\nssh-ed25519 AAAAC3NzaAddedMeanwhile phone\n"]

        def someone():
            if late:
                with open(self.file, "ab") as f:
                    f.write(late.pop())
        authorized.change(str(self.file), lambda data: authorized.with_line(data, "dc-a-0001@gce.77", KEY), someone)
        data = self.file.read_bytes()
        self.assertIn(b"AddedMeanwhile phone\n", data)
        self.assertTrue(data.endswith(b"devcloud-host:dc-a-0001@gce.77\n"))

    def test_permissions_changed_meanwhile_are_kept(self):
        self.write(THEIRS, mode=0o644)
        authorized.change(str(self.file), lambda data: authorized.with_line(data, "dc-a-0001@gce.77", KEY),
                          lambda: self.file.chmod(0o400))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o400)

    def test_a_file_that_changes_every_time_is_left_alone(self):
        self.write(THEIRS)
        with self.assertRaises(OSError):
            authorized.change(str(self.file), lambda data: authorized.with_line(data, "dc-a-0001@gce.77", KEY),
                              lambda: self.file.write_bytes(os.urandom(8)))
        self.assertNotIn(b"devcloud-host", self.file.read_bytes())
        self.assertEqual(self.beside(), ["authorized_keys"])

    def test_two_at_once_lose_neither_line(self):
        self.write(THEIRS)
        source = pathlib.Path(authorized.__file__)
        running = [subprocess.Popen([sys.executable, "-I", str(source), "add", f"dc-a-{i:04}@gce.77", KEY], stdout=subprocess.DEVNULL,
                                    env={"HOME": str(self.home)}) for i in range(8)]
        self.assertEqual([p.wait() for p in running], [0] * 8)
        self.assertEqual(self.run_("list")[1].__len__(), 8)
        self.assertTrue(self.file.read_bytes().startswith(THEIRS))


if __name__ == "__main__":
    unittest.main()
