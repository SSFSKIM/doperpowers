"""The key of a host that sessions move to, from the driver's side (driver/macs.py): who gets a line on the person's Macs, and
that it goes with the server, also from a Mac that was asleep then. The Macs are homes in a temporary folder
(driver_fixtures.FakeMacs), "here" the one the driver runs on, which macs.toml calls "desk"."""
import base64
import json
import re
import subprocess
import unittest

import _path  # noqa: F401
from devcloudlib import descriptor
from driver import macs, ops, reaper
from driver.ssh import Result

from driver_fixtures import NOW, vm_labels
from test_driver_up import UpBase

KEY = "AAAAC3NzaC1lZDI1NTE5AAAAI" + "MadeUpHostKey".ljust(43, "x")
HOUR = 3600
THEIRS = "ssh-ed25519 AAAAC3NzaPersonsOwnKey laptop\n"
MACS = """\
[[mac]]
names = ["desk", "desk-1"]
address = "100.64.0.7"
host_key = "ssh-ed25519 AAAAC3NzaDeskHostKey root@desk"

[[mac]]
names = ["book"]
address = "100.64.0.8"
host_key = "ssh-ed25519 AAAAC3NzaBookHostKey"
"""
DESK = """
[desk]
provisioning_secret_v2 = "maws-code"
delegation_id = "0123456789abcdef0123456789abcdef"
"""


class MacsBase(UpBase):
    def setUp(self):
        super().setUp()
        (self.profile_dir / "macs.toml").write_text(MACS)
        toml = self.profile_dir / "driver.toml"
        toml.write_text(toml.read_text() + DESK)
        for name in ("here", "book"):
            self.macs.file(name).parent.mkdir(parents=True)
            self.macs.file(name).write_text(THEIRS)
        self.behave(capabilities=["user_data"])     # no images, so the reaper builds none
        self.gives()

    def gives(self, key=KEY, word=None):
        """What answers under the host's name gives `key`, and the word of its descriptor: the one `up` staged on the newest
        server, unless it is another machine with one of its own."""
        def answer(target, command):
            self.assertIn("/etc/devcloud/boot.env && cat ~dev/.ssh/devcloud_macs.pub", command)
            return Result(0, f'"{word or self.staged().moves}"\nssh-ed25519 {key} {target}\n', "", False)
        self.remote.rules = [r for r in self.remote.rules if "devcloud_macs" not in r["needle"]]
        self.remote.on("devcloud_macs.pub", fn=answer)

    def staged(self):
        """The newest server's descriptor, as its user-data carries it."""
        request = [c for c in self.state()["calls"] if c["op"] == "create"][-1]["input"]
        content = [base64.b64decode(c).decode() for c in re.findall(r"content: (\S+)", request["user_data"])]
        return descriptor.parse(next(c for c in content if "DEVCLOUD_NAME" in c))

    def lines(self, name):
        """The hosts with a line there, by their names where their account is the profile's; whatever else the file held has
        to be there still."""
        text = self.macs.file(name).read_text()
        self.assertTrue(text.startswith(THEIRS), text)
        return [re.sub(r"@main\..*", "", host) for host in re.findall(r"devcloud-host:(\S+)$", text, re.M)]

    def both(self):
        return self.lines("here"), self.lines("book")

    def enrolled(self, name="dc-vm-7f3a", **kw):
        """A server that `up --enroll` made earlier, its lines on both Macs."""
        sid = self.add_server(name, vm_labels(**{"lifetime": "keep", "devcloud-enroll": "key", "devcloud-macs": "1", **kw}))
        for mac in (None, self.ctx.macs[1]):
            self.macs.at(mac, ["add", f"{name}@main.{sid}", KEY])
        self.macs.calls.clear()

    def server_gone(self, name="dc-vm-7f3a"):
        state = self.state()
        state["servers"] = [s for s in state["servers"] if s["name"] != name]
        self.state_file.write_text(json.dumps(state))

    def server_stopped(self, name="dc-vm-7f3a"):
        state = self.state()
        next(s for s in state["servers"] if s["name"] == name)["state"] = "terminated"
        self.state_file.write_text(json.dumps(state))

    def killed_at(self, *where):
        """The driver killed as it goes to that Mac with that verb."""
        def kill(name, args):
            if (name, args[0]) == where:
                raise KeyboardInterrupt
        self.macs.on_call = kill

    def reap(self, bounded=False):
        return reaper.run(self.ctx, bounded=bounded)

    def reap_log(self):
        path = self.state_dir / "reap.log"
        return path.read_text() if path.exists() else ""


class LetInTest(MacsBase):
    def test_an_enrolled_host_gets_a_line_on_both_macs_and_tries_them(self):
        self.assertEqual(self.up(enroll=True), 0)
        self.assertEqual(self.both(), (["dc-vm-7f3a"], ["dc-vm-7f3a"]))
        self.assertIn(f'from="100.64.0.0/10,fd7a:115c:a1e0::/48,127.0.0.1,::1" ssh-ed25519 {KEY} devcloud-host:dc-vm-7f3a@main.'
                      f'{self.servers()["dc-vm-7f3a"]["id"]}\n', self.macs.file("book").read_text())
        tried = [c for c in self.remote.calls if c["command"].startswith("ssh -o BatchMode=yes")]
        self.assertEqual([(c["command"].split()[-2], c["user"], c["target"]) for c in tried],
                         [("desk", "dev", "dc-vm-7f3a"), ("book", "dev", "dc-vm-7f3a")])
        self.assertIn("macs      book takes dc-vm-7f3a's ssh", self.out.getvalue())

    def test_the_descriptor_says_so_and_no_label_holds_the_key(self):
        self.up(enroll=True)
        self.assertRegex(self.staged().moves, r"[0-9a-f]{32}")
        self.assertNotIn(KEY, str(self.state()))

    def test_a_host_nobody_asked_it_for_is_as_before(self):
        # The MAWS project alone enrolls a host too; only --enroll asks for one that sessions move to.
        self.macs.asleep = {"book"}
        for name, kw in (("dc-vm-7f3a", {}), ("dc-vm-7f3b", {"project": ["maws"]})):
            with self.subTest(kw=kw):
                self.up(**kw)
                self.assertIsNone(self.staged().moves)
                self.assertNotIn("devcloud-macs", self.servers()[name]["labels"])
                self.macs.calls.clear()
                self.assertEqual(ops.down(self.ctx, name, force=True), 0)
                self.assertEqual(self.macs.calls, [])       # nothing of it is on a Mac, so none is waited for
        self.assertEqual(self.both(), ([], []))
        self.assertEqual(self.remote.commands("devcloud_macs"), [])
        self.assertNotIn("macs  ", self.out.getvalue())
        self.assertNotIn("its key", self.out.getvalue())

    def test_the_lease_end_of_a_host_nobody_asked_it_for_is_as_before(self):
        self.up(project=["maws"], ttl="1h")
        self.server_stopped()
        self.macs.asleep = {"book"}
        self.clock.now += 2 * HOUR
        self.reap()
        self.assertEqual(self.servers(), {})
        self.assertNotIn("drop", [args[0] for _, args in self.macs.calls])
        self.assertNotIn("its key", self.reap_log())

    def test_a_profile_without_macs_makes_the_host_as_before_and_says_what_it_lacks(self):
        (self.profile_dir / "macs.toml").unlink()
        self.assertEqual(self.up(enroll=True), 0)
        self.assertEqual(self.both(), ([], []))
        self.assertIn("could not move back", self.out.getvalue())

    def test_a_creation_that_fails_leaves_no_line(self):
        self.booted(failed="apply")
        self.assertEqual(self.refused(enroll=True)[0], 1)
        self.assertEqual(self.both(), ([], []))
        self.assertNotIn("devcloud-macs", self.servers()["dc-vm-7f3a"]["labels"])

    def test_a_host_that_cannot_be_marked_gets_no_line(self):
        self.behave(fail={"set-labels": 1})
        code, message = self.refused(enroll=True)
        self.assertEqual(code, 1)
        self.assertIn("could not be marked", message)
        self.assertIn("kept for inspection", message)
        self.assertEqual((self.both(), macs.owed(self.ctx, "desk"), macs.owed(self.ctx, "book")), (([], []), {}, {}))

    def test_only_the_host_itself_is_let_in(self):
        # Another machine of the tailnet that answers to the name does not have the word of the new server's descriptor.
        for given in ({"word": "0a" * 16}, {"word": " "}, {"key": "AAAAB3NzaRsa"}, {"key": ""}):
            with self.subTest(given=given):
                self.gives(**given)
                self.ctx = self.make_ctx(token_hex=lambda: next(self.hexes))
                code, message = self.refused(enroll=True, confirmed=True)
                self.assertEqual(code, 1)
                self.assertIn("gave no key of its own", message)
                self.assertIn("kept for inspection", message)
                self.assertEqual(self.both(), ([], []))

    def test_an_up_killed_between_the_macs_is_finished_by_the_reaper(self):
        self.killed_at("book", "add")
        with self.assertRaises(KeyboardInterrupt):
            self.up(enroll=True)
        self.assertEqual(self.both(), (["dc-vm-7f3a"], []))
        self.assertEqual(self.servers()["dc-vm-7f3a"]["labels"]["devcloud-macs"], "1")
        self.macs.on_call = lambda name, args: None
        self.reap()
        self.assertEqual(self.both(), (["dc-vm-7f3a"], ["dc-vm-7f3a"]))

    def test_a_mac_that_can_note_nothing_gives_no_line(self):
        self.state_dir.mkdir(exist_ok=True)
        (self.state_dir / "macs").write_text("a file where the folder goes")
        self.assertIn("could not note", self.refused(enroll=True)[1])
        self.assertEqual(self.both(), ([], []))

    def test_macs_toml_that_does_not_read_makes_nothing(self):
        (self.profile_dir / "macs.toml").write_text(MACS.replace("host_key", "hostkey", 1))
        self.assertEqual(self.refused(enroll=True)[0], 2)
        self.assertNotIn("create", self.ops())

    def test_a_build_env_that_names_no_user_makes_nothing(self):
        # The host is asked for the key in `~<user>` by a line that root's shell reads.
        for user, code in (("DEVCLOUD_USER='dev; id'\n", 2), ("", 1)):
            with self.subTest(user=user):
                (self.profile_dir / "build.env").write_text(user + "DEVCLOUD_UID=1001\nDEVCLOUD_HOME=/Users/dev\n")
                self.ctx = self.make_ctx(token_hex=lambda: next(self.hexes))
                got, message = self.refused(enroll=True)
                self.assertEqual(got, code)
                self.assertIn("DEVCLOUD_USER", message)
                self.assertEqual((self.ops(), self.remote.calls), ([], []))

    def test_a_dry_run_says_which_macs_and_writes_nowhere(self):
        self.up(enroll=True, dry_run=True)
        self.assertIn("macs      desk, book: the host gets a key that opens a shell there", self.out.getvalue())
        self.assertEqual((self.macs.calls, self.both()), ([], ([], [])))

    def test_a_mac_that_ssh_does_not_reach_from_the_host_is_said(self):
        self.remote.on("ssh -o BatchMode=yes", code=255, err="ssh: connect to host 100.64.0.7 port 22: Connection refused\n")
        self.assertEqual(self.up(enroll=True), 0)
        self.assertIn("ssh to it from there fails: ssh: connect to host 100.64.0.7 port 22: Connection refused", self.out.getvalue())


class SleepingMacTest(MacsBase):
    def test_one_asleep_at_the_creation_gets_the_line_once_it_wakes(self):
        self.macs.asleep = {"book"}
        self.assertEqual(self.up(enroll=True), 0)
        self.assertEqual(self.both(), (["dc-vm-7f3a"], []))
        self.assertIn("book was not given dc-vm-7f3a's key (no answer in time)", self.out.getvalue())
        self.reap()
        self.assertEqual(self.lines("book"), [])
        self.macs.asleep = set()
        self.reap()
        self.assertEqual(self.lines("book"), ["dc-vm-7f3a"])
        self.assertEqual(macs.owed(self.ctx, "book"), {})

    def test_a_mac_without_a_scheduled_reaper_brings_it_with_its_next_up_or_ls(self):
        self.macs.asleep = {"book"}
        self.up(enroll=True)
        self.macs.calls.clear()
        self.reap(bounded=True)
        self.reap(bounded=True)         # one that is asleep costs such a run ten seconds, so not every time
        self.assertEqual([name for name, _ in self.macs.calls].count("book"), 1)
        self.macs.asleep = set()
        self.clock.now += macs.TRY_EVERY
        self.reap(bounded=True)
        self.assertEqual(self.lines("book"), ["dc-vm-7f3a"])

    def test_what_is_owed_is_whole_or_not_there(self):
        folder = self.state_dir / "macs" / "book" / "owed"
        folder.mkdir(parents=True)
        (folder / "dc-a-0001@main.7").write_text("")
        (folder / ".dc-a-0002@main.8.devcloud-1.tmp").write_text(KEY)
        (folder / "dc-a-0003@main.9").symlink_to(folder / "taken away by another run just now")
        (folder / "dc-a-0004@main.5").write_text(KEY + "\n")
        self.assertEqual(macs.owed(self.ctx, "book"), {"dc-a-0004@main.5": KEY})

    def test_one_asleep_through_the_hosts_whole_life_never_gets_it(self):
        self.macs.asleep = {"book"}
        self.up(enroll=True)
        self.assertEqual(ops.down(self.ctx, "dc-vm-7f3a", force=True), 0)
        self.macs.asleep = set()
        self.reap()
        self.assertEqual(self.both(), ([], []))
        self.assertEqual(macs.owed(self.ctx, "book"), {})

    def test_one_asleep_at_the_deletion_loses_the_line_at_a_later_run(self):
        self.enrolled()
        self.reap()                     # it was looked at just now, so nothing but the deletion makes the next run look
        self.macs.asleep = {"book"}
        ops.down(self.ctx, "dc-vm-7f3a", force=True)
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.assertIn("its key may still be on book (no answer in time)", self.out.getvalue())
        self.reap()
        self.assertEqual(self.lines("book"), ["dc-vm-7f3a"])
        self.macs.asleep = set()
        self.reap()
        self.assertEqual(self.both(), ([], []))

    def test_this_mac_asleep_while_another_deleted_loses_it_at_its_own_next_run(self):
        self.enrolled()
        self.server_gone()
        self.reap(bounded=True)         # as `up` and `ls` run it, where no reaper is scheduled
        self.assertEqual(self.lines("here"), [])


class GoneTest(MacsBase):
    def test_down_takes_it_off_both(self):
        self.enrolled()
        self.enrolled("dc-other-0001")
        self.assertEqual(ops.down(self.ctx, "dc-vm-7f3a", force=True), 0)
        self.assertEqual(self.both(), (["dc-other-0001"], ["dc-other-0001"]))
        self.assertIn("its key is off desk, book", self.out.getvalue())

    def test_the_reaper_takes_it_off_with_the_server_whose_lease_ended(self):
        self.enrolled(lifetime="ttl", expires=NOW - HOUR)
        self.server_stopped()
        self.reap()
        self.assertEqual(self.both(), ([], []))
        self.assertIn("its key is off desk, book", (self.state_dir / "reap.log").read_text())

    def test_a_server_deleted_in_the_clouds_console(self):
        self.enrolled()
        self.reap()
        self.server_gone()
        self.reap()                     # the line here says that a host is gone, so the other Mac is looked at in the same run
        self.assertEqual(self.both(), ([], []))
        self.assertIn("took the key of dc-vm-7f3a@main.", (self.state_dir / "reap.log").read_text())

    def test_one_that_a_bounded_run_noticed_leaves_the_other_mac_at_the_next_scheduled_one(self):
        self.enrolled()
        self.reap()
        self.server_gone()
        self.reap(bounded=True)
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.reap()
        self.assertEqual(self.both(), ([], []))

    def test_one_noticed_while_the_other_mac_slept_leaves_it_once_it_wakes(self):
        self.enrolled()
        self.reap()
        self.server_gone()
        self.macs.asleep = {"book"}
        self.reap()
        self.reap()
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.macs.asleep = set()
        self.reap()
        self.assertEqual(self.both(), ([], []))
        self.macs.calls.clear()
        self.reap()
        self.assertEqual({name for name, _ in self.macs.calls}, {"here"})      # settled, so its look counts again

    def test_a_run_or_a_down_killed_between_the_macs_is_finished_by_the_next_run(self):
        for verb, cut_short in (("list", self.reap), ("drop", lambda: ops.down(self.ctx, "dc-vm-7f3a", force=True))):
            with self.subTest(verb=verb):
                self.enrolled()
                self.reap()
                if verb == "list":
                    self.server_gone()
                self.killed_at("book", verb)
                with self.assertRaises(KeyboardInterrupt):
                    cut_short()
                self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
                self.macs.on_call = lambda name, args: None
                self.reap()
                self.assertEqual(self.both(), ([], []))

    def test_one_gone_since_the_run_listed_it_does_not_pass_as_there_on_the_other_mac(self):
        self.enrolled()
        self.reap()

        def noticed_by_an_ls_meanwhile(name, args):
            self.macs.on_call = lambda name, args: None
            self.server_gone()
            self.reap(bounded=True)
            self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.macs.on_call = noticed_by_an_ls_meanwhile
        self.reap()
        self.assertEqual(self.both(), ([], []))

    def test_a_line_brought_while_its_host_is_deleted_goes_at_the_next_run(self):
        self.reap()                     # the other Mac was looked at just before
        self.macs.asleep = {"book"}
        self.up(enroll=True)
        self.macs.asleep = set()

        def deleted_elsewhere(name, args):
            if name == "book" and args[0] == "add":
                self.macs.on_call = lambda name, args: None
                ops.down(self.ctx, "dc-vm-7f3a", force=True)
        self.macs.on_call = deleted_elsewhere
        self.reap()
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.reap()
        self.assertEqual(self.both(), ([], []))

    def test_a_later_server_of_the_same_name_does_not_keep_the_earlier_ones_line(self):
        self.enrolled()
        self.server_gone()
        self.add_server("dc-vm-7f3a", vm_labels(lifetime="keep"), sid="9009")
        self.reap()
        self.assertEqual(self.both(), ([], []))

    def test_macs_toml_that_does_not_read_leaves_this_macs_own_file_looked_after(self):
        self.enrolled()
        self.server_gone()
        (self.profile_dir / "macs.toml").write_text("[[mac")
        self.ctx = self.make_ctx()
        self.reap()
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.assertIn("looked after on this Mac alone", self.err.getvalue())

    def test_a_line_this_mac_never_had_is_found_within_hours(self):
        self.reap()
        self.macs.at(self.ctx.macs[1], ["add", "dc-old-0009@main.9", KEY])
        self.reap()
        self.assertEqual(self.lines("book"), ["dc-old-0009"])
        self.clock.now += macs.LOOK_EVERY
        self.reap()
        self.assertEqual(self.lines("book"), [])

    def test_a_listing_that_fails_drops_nothing(self):
        self.enrolled()
        self.behave(fail={"list": 1})
        self.server_gone()
        self.assertEqual(self.reap(), 1)
        self.assertEqual(self.both(), (["dc-vm-7f3a"], ["dc-vm-7f3a"]))
        self.behave(fail={})
        self.reap()                     # the other Mac's too, though it was looked at just now
        self.assertEqual(self.both(), ([], []))

    def test_a_profile_without_the_hosts_account_knows_nothing_of_it(self):
        # A temporary profile, or one that has not been synced yet, run on the same Mac.
        self.enrolled()
        toml = self.profile_dir / "driver.toml"
        toml.write_text(toml.read_text().replace('"main"', '"other"'))
        for file in (self.profile_dir / "providers").glob("main.pass.json"):
            file.rename(file.with_name("other.pass.json"))
        (self.profile_dir / "providers/.pass/main").rename(self.profile_dir / "providers/.pass/other")
        self.server_gone()
        self.ctx = self.make_ctx()
        self.assertEqual(self.reap(), 0, self.err.getvalue())
        self.assertEqual(self.both(), (["dc-vm-7f3a"], ["dc-vm-7f3a"]))
        self.assertIn("desk has the key of dc-vm-7f3a@main.", self.err.getvalue())

    def test_a_host_made_while_the_reaper_runs_keeps_its_line(self):
        def up_elsewhere(name, args):
            if name == "here" and args == ["list"] and not self.servers():
                self.enrolled("dc-new-0003")        # made, and its lines put, after this run listed the servers
        self.macs.on_call = up_elsewhere
        self.assertEqual(self.reap(), 0)
        self.macs.on_call = lambda name, args: None
        self.reap()
        self.assertEqual(self.both(), (["dc-new-0003"], ["dc-new-0003"]))

    def test_no_server_opens_a_mac_by_what_its_cloud_says_of_it(self):
        # Who holds a cloud account's credential can make a server with any label; only `up` puts a key on a Mac.
        self.add_server("dc-evil-0666", vm_labels(lifetime="keep", **{"devcloud-enroll": "key", "devcloud-macs": "1",
                                                                      "devcloud-key": KEY.lower()}))
        self.clock.now += macs.LOOK_EVERY
        self.reap()
        self.assertEqual(self.both(), ([], []))
        self.assertNotIn("add", [args[0] for _, args in self.macs.calls])

    def test_a_host_that_is_not_enrolled_touches_no_other_mac(self):
        self.reap()
        self.macs.calls.clear()
        self.add_server("dc-vm-7f3a", vm_labels(lifetime="keep"))
        ops.down(self.ctx, "dc-vm-7f3a", force=True)
        self.assertEqual(self.macs.calls, [])
        self.assertNotIn("key", self.out.getvalue())

    def test_a_bounded_run_asks_no_other_mac(self):
        self.enrolled(lifetime="ttl", expires=NOW - HOUR)
        self.server_stopped()
        self.reap(bounded=True)
        self.assertEqual({name for name, _ in self.macs.calls}, {"here"})
        self.assertEqual(self.both(), ([], ["dc-vm-7f3a"]))
        self.reap()
        self.assertEqual(self.both(), ([], []))


class AskTest(MacsBase):
    def test_another_mac_is_asked_over_the_persons_own_ssh(self):
        asked = []

        def run(argv, **kw):
            asked.append(argv)
            return subprocess.CompletedProcess(argv, 0, b"a login shell's word\n" + b'{"hosts": ["dc-a-0001"]}\n', b"")
        self.assertEqual(macs.ask(self.ctx.macs[1], ["drop", "dc-b-0002@main.7"], run=run), {"dc-a-0001"})
        self.assertEqual(asked[0][0], "ssh")
        self.assertIn("BatchMode=yes", asked[0])
        self.assertEqual(asked[0][-3:], ["--", "book", "/usr/bin/python3 -I - drop dc-b-0002@main.7"])

    def test_no_answer_says_why(self):
        for code, out, err in ((255, b"", b"warning\nssh: connect to host book: No route to host\n"), (0, b"", b"")):
            with self.subTest(code=code), self.assertRaises(macs.NotDone) as caught:
                macs.ask(self.ctx.macs[1], ["list"], run=lambda argv, **kw: subprocess.CompletedProcess(argv, code, out, err))
            self.assertIn("No route to host" if code else "its answer is none", str(caught.exception))

    def test_a_bounded_run_waits_no_longer_than_it_has(self):
        waited = []

        def run(argv, timeout, **kw):
            waited.append(timeout)
            return subprocess.CompletedProcess(argv, 0, b'{"hosts": []}\n', b"")
        for within in (None, 120, 7):
            macs.ask(None, ["list"], run=run, within=within)
        with self.assertRaises(macs.NotDone):
            macs.ask(None, ["list"], run=run, within=1)
        self.assertEqual(waited, [macs.TIMEOUT, macs.TIMEOUT, 7])


if __name__ == "__main__":
    unittest.main()
