"""`ls`, `ssh`, `lease` and `down` (M3's decisions) against the stand-in
provider and stand-in hosts; and every merge of a server's labels made under
this Mac's lock for the host (EN.G1's plan, §5), so a lease and a handover
side by side each keep the other's write."""
import ast
import io
import json
import pathlib
import threading
import time
from unittest import mock

import _path  # noqa: F401
import _path as paths
from driver import cli, images, ops, owner, reaper
from driver.errors import DriverError
from driver.ssh import Result

from driver_fixtures import NOW, READY, SESSION, DriverBase, status_json, thread_answer, vm_labels

HOUR = 3600


class OpsBase(DriverBase):
    def fails(self, fn):
        with self.assertRaises(DriverError) as caught:
            fn()
        return caught.exception.code, str(caught.exception)


class LsTest(OpsBase):
    def test_rows_and_the_unconfirmed_count(self):
        self.add_server("dc-a-0001", vm_labels(expires=NOW + 2 * HOUR, **{"devcloud-creator": "abcd1234"}))
        self.add_server("dc-b-0002", vm_labels(expires=NOW - 600, **{"devcloud-held": "1"}))
        self.add_server("dc-k-0003", vm_labels(lifetime="keep", confirmed=True))
        self.add_server("dc-u-0005", vm_labels(lifetime="keep"), created=NOW - 50 * HOUR)
        self.add_server("dc-bake-0004", {"devcloud": "builder"}, created=NOW - 60)
        self.tailnet_nodes += [{"name": "dc-a-0001", "online": True, "tags": ["tag:devcloud"]},
                               {"name": "dc-gone-0009", "online": False, "tags": ["tag:devcloud"]},
                               {"name": "macbook", "online": True, "tags": []}]
        self.assertEqual(ops.ls(self.ctx), 0)
        out = self.out.getvalue()
        self.assertTrue(out.startswith("unconfirmed 3/3"), out)
        self.assertRegex(out, r"dc-a-0001\s+fake/main\s+ttl\s+in 2h\s+running\s+1h0m\s+0.1178 EUR/h\s+0.12 EUR\s+abcd1234")
        self.assertRegex(out, r"dc-u-0005\s+fake/main\s+keep\s+-\s+running\s+2d2h\s+0.1178 EUR/h\s+5.89 EUR")
        self.assertRegex(out, r"dc-b-0002 .*ended 10m ago\s+held")
        self.assertRegex(out, r"dc-k-0003\s+fake/main\s+keep\s+-")
        self.assertRegex(out, r"dc-gone-0009\s+tailnet only")
        header = out.splitlines()[1].split()
        self.assertEqual(header[-2:], ["OWNER", "IDLE"], "the thread that owns it, which may not have made it")
        self.assertNotIn("macbook", out)
        self.assertNotIn("dc-bake-0004", out)

    def test_json(self):
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR))
        self.assertEqual(ops.ls(self.ctx, as_json=True), 0)
        data = json.loads(self.out.getvalue())
        self.assertEqual(data["unconfirmed"], {"alive": 1, "cap": 3})
        self.assertEqual(data["vms"][0]["created"], NOW - 3600)
        self.assertEqual(data["vms"][0]["name"], "dc-a-0001")
        self.assertEqual(data["vms"][0]["expires"], NOW + HOUR)

    def test_json_no_reap_lists_even_expired_hosts_without_maintenance(self):
        self.add_server("dc-off-0002", vm_labels(expires=NOW - HOUR), state="off")
        with mock.patch.object(reaper, "run", wraps=reaper.run) as run:
            self.assertEqual(cli.main(["ls", "--json", "--no-reap"], ctx=self.ctx,
                                      host_marker=self.tmp / "no-boot.env"), 0)
            run.assert_not_called()
        self.assertEqual([vm["name"] for vm in json.loads(self.out.getvalue())["vms"]], ["dc-off-0002"])

    def test_json_stays_json_when_the_reaper_deleted_something(self):
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR))
        self.add_server("dc-off-0002", vm_labels(expires=NOW - HOUR), state="off")
        self.assertEqual(ops.ls(self.ctx, as_json=True), 0)
        data = json.loads(self.out.getvalue())
        self.assertEqual([vm["name"] for vm in data["vms"]], ["dc-a-0001"])
        self.assertIn("reap: deleted dc-off-0002", self.err.getvalue())

    def test_a_failing_list_is_named_and_the_rest_shown(self):
        self.behave(fail={"list": 1})
        self.assertEqual(ops.ls(self.ctx), 0)
        self.assertIn("account main", self.err.getvalue())

    def test_a_failing_edit_of_the_working_file_leaves_ls_working(self):
        (self.profile_dir / "providers" / "fake").write_text("#!/bin/sh\nexit 1\n")
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR))
        ops.ls(self.ctx)
        self.assertIn("dc-a-0001", self.out.getvalue())


class SshTest(OpsBase):
    def setUp(self):
        super().setUp()
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR), sid="501")

    def test_the_user_over_the_tailnet_and_the_command_as_given(self):
        ops.ssh(self.ctx, "dc-a-0001", root=False, command=["cd ~/x && devenv validate"])
        call = self.remote.calls[-1]
        self.assertEqual((call["kind"], call["target"], call["alias"], call["user"]),
                         ("interactive", "dc-a-0001", "devcloud-main-501", "dev"))
        self.assertEqual(call["command"], "cd ~/x && devenv validate")
        ops.ssh(self.ctx, "dc-a-0001", root=False, command=["sminos", "spawn", "acc", "reply ok and stop"])
        self.assertEqual(self.remote.calls[-1]["command"], "sminos spawn acc 'reply ok and stop'")

    def test_refuses_a_departing_or_held_host_unless_root(self):
        for state in ("departing", "held", "departed"):
            with self.subTest(state=state):
                self.remote.rules = []
                self.remote.on("status.json", out=status_json(lifecycle=state))
                code, message = self.fails(lambda: ops.ssh(self.ctx, "dc-a-0001", root=False, command=["true"]))
                self.assertEqual(code, 1)
                self.assertIn(state, message)
                self.assertIn("--root", message)
                self.assertEqual(ops.ssh(self.ctx, "dc-a-0001", root=True, command=["true"]), 0)
                self.assertEqual(self.remote.calls[-1]["user"], "root")

    def test_an_unknown_name(self):
        self.assertEqual(self.fails(lambda: ops.ssh(self.ctx, "dc-nope-0000", root=False, command=[]))[0], 1)


class LeaseTest(OpsBase):
    def setUp(self):
        super().setUp()
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR), created=NOW - 10 * HOUR)

    def test_writes_the_host_then_the_label_with_the_value_the_host_printed(self):
        printed = NOW + 2 * HOUR + 7
        self.remote.on("devcloud lease set", out=f"{printed}\n")
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "2h"), 0)
        self.assertIn(f"devcloud lease set {NOW + 2 * HOUR}", self.remote.commands()[-1])
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-expires"], str(printed))
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-by"], "testmac", "the full set kept")

    def test_a_host_that_refuses_or_does_not_answer_leaves_the_label(self):
        for code in (3, 255):
            with self.subTest(code=code):
                self.remote.rules = []
                self.remote.on("devcloud lease set", code=code)
                self.assertEqual(self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))[0], 1)
                self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-expires"], str(NOW + HOUR))
        self.assertNotIn("set-labels", self.ops())

    def real_host(self, expires, before_write=None):
        """The host's own `devcloud lease set`, its real code under its real
        lock, over a descriptor in the test's directory; `before_write` runs
        just before the driver's command reaches it (another Mac's write)."""
        import contextlib
        import io
        from devcloudlib import descriptor, lease
        from test_lease import BASE
        desc = self.tmp / "host-boot.env"
        desc.write_text(BASE + (f"DEVCLOUD_EXPIRES={expires}\n" if expires is not None else ""))
        paths = dict(desc_path=desc, lock_path=self.tmp / "host-lifecycle.lock", status_path=self.tmp / "host-status.json")

        def host_set(value, cap=None):
            out, said = io.StringIO(), []
            with contextlib.redirect_stdout(out):
                code = lease.set_lease(value, cap=cap, out=said.append, **paths)
            return code, out.getvalue(), "\n".join(said)

        def lease_set(target, command):
            if before_write:
                before_write(host_set)
            parsed = lease.parse_set(command.split()[3:])
            code, out, err = host_set(*parsed)
            return Result(code, out, err, False)

        self.remote.on("devcloud lease set", fn=lease_set)
        # The host's lease read on its own (what a driver deciding before the write would read).
        self.remote.on("DEVCLOUD_EXPIRES", fn=lambda target, command: Result(
            0, f"{descriptor.load(desc).expires or ''}\n", "", False))
        return lambda: descriptor.load(desc).expires

    def test_any_lease_needs_no_yes_and_sends_no_cap(self):
        held = self.real_host(NOW + HOUR)
        # Created 10 h ago: 100 h more is far past the old 72 h lifetime cap, which is gone (§2).
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "100h"), 0)
        self.assertNotIn("--cap", self.remote.commands()[-1])
        self.assertEqual(held(), NOW + 100 * HOUR)
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "30m"), 0)
        self.assertEqual(held(), NOW + 30 * 60)

    def test_the_label_write_goes_through_the_gate(self):
        self.remote.on("devcloud lease set", out=f"{NOW + 2 * HOUR}\n")
        self.behave(drop_on_get="devcloud")
        self.assertEqual(self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))[0], 1)
        self.assertNotIn("set-labels", self.ops())

    def test_a_bad_duration_is_usage(self):
        self.assertEqual(self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "soon"))[0], 2)


def kind(ephemeral, state="joined", name="dc-a-0001", detail=""):
    return json.dumps({"ephemeral": ephemeral, "wanted": ephemeral, "state": state, "name": name,
                       "detail": detail}) + "\n"


class LeaseKeepAndRejoinTest(OpsBase):
    """`lease <n> keep`, and the wait for the rejoin a lease write
    starts when it changes the kind of the host's tailnet node (§4.1)."""

    def setUp(self):
        super().setUp()
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR), created=NOW - 10 * HOUR)

    def test_keep_removes_the_lease_on_the_host_then_relabels_it_kept(self):
        self.remote.on("devcloud lease set", out="keep\n")
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "keep"), 0)
        self.assertEqual(self.remote.commands("lease set"), ["devcloud lease set keep"])
        labels = self.servers()["dc-a-0001"]["labels"]
        self.assertEqual(labels["devcloud-lifetime"], "keep")
        self.assertNotIn("devcloud-confirmed", labels, "keeping it does not take it out of the count")
        self.assertNotIn("devcloud-expires", labels)
        self.assertEqual(labels["devcloud-by"], "testmac", "the full set kept")
        self.assertIn("is kept, without a lease", self.out.getvalue())
        self.assertEqual(self.remote.commands("tailnet.json"), [], "waited for a rejoin the host did not start")

    def test_waits_for_the_host_to_come_back_as_the_kind_the_host_named(self):
        self.remote.on("devcloud lease set", out="rejoin non-ephemeral\nkeep\n")
        self.remote.on("tailnet.json", code=255, times=2)                       # the rejoin cut the connection
        self.remote.on("tailnet.json", out=kind(True, state="rejoining"), times=1)
        self.remote.on("tailnet.json", out=kind(False))
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "keep"), 0)
        self.assertEqual(len(self.remote.commands("tailnet.json")), 4)
        self.assertEqual({c["target"] for c in self.remote.calls}, {"dc-a-0001"}, "reached it by another name")
        self.assertIn("back on the tailnet as a non-ephemeral node, under the same name", self.out.getvalue())

    def test_a_complete_answer_cut_off_by_the_rejoin_is_honored(self):
        # The rejoin can log the node out after `lease set` released the lock, before SSH delivered its exit.
        for code in (255, None, -1):
            with self.subTest(code=code):
                self.remote.rules = []
                state = self.state()
                state["servers"][0]["labels"] = vm_labels(expires=NOW + HOUR)
                self.state_file.write_text(json.dumps(state))
                self.remote.on("devcloud lease set", code=code, out="rejoin non-ephemeral\nkeep\n")
                self.remote.on("tailnet.json", out=kind(False))
                self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "keep"), 0)
                labels = self.servers()["dc-a-0001"]["labels"]
                self.assertEqual((labels["devcloud-lifetime"], labels.get("devcloud-expires")), ("keep", None))
                self.assertIn("back on the tailnet as a non-ephemeral node", self.out.getvalue())

    def test_a_cut_off_answer_without_a_rejoin_line_is_still_a_failure(self):
        self.remote.on("devcloud lease set", code=255, out=f"{NOW + 2 * HOUR}\n")
        self.assertEqual(self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))[0], 1)
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-expires"], str(NOW + HOUR))

    def test_a_kept_host_given_a_lease_rejoins_as_ephemeral(self):
        self.remote.on("devcloud lease set", out=f"rejoin ephemeral\n{NOW + 2 * HOUR}\n")
        self.remote.on("tailnet.json", out=kind(True))
        self.assertEqual(ops.lease(self.ctx, "dc-a-0001", "2h"), 0)
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-expires"], str(NOW + 2 * HOUR),
                         "the label waits on the rejoin")
        self.assertIn("back on the tailnet as an ephemeral node, under the same name", self.out.getvalue())

    def test_a_failed_rejoin_names_its_reason_and_the_retry(self):
        self.remote.on("devcloud lease set", out=f"rejoin ephemeral\n{NOW + 2 * HOUR}\n")
        self.remote.on("tailnet.json", out=kind(True, state="failed", detail="lacks the devices:core scope"))
        code, message = self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))
        self.assertEqual(code, 1)
        self.assertIn("devices:core", message)
        self.assertIn("every 5 minutes", message)
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-expires"], str(NOW + 2 * HOUR),
                         "the lease is set on the host, so its label is too")

    def test_a_host_back_under_another_name_is_a_failure_naming_it(self):
        self.remote.on("devcloud lease set", out=f"rejoin ephemeral\n{NOW + 2 * HOUR}\n")
        self.remote.on("tailnet.json", out=kind(True, name="dc-a-0001-1", detail="an older node holds the name"))
        code, message = self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))
        self.assertEqual(code, 1)
        self.assertIn("dc-a-0001-1", message)

    def test_a_host_that_never_comes_back_fails_after_the_wait(self):
        self.remote.on("devcloud lease set", out=f"rejoin ephemeral\n{NOW + 2 * HOUR}\n")
        self.remote.on("tailnet.json", code=255)
        start = self.clock()
        code, message = self.fails(lambda: ops.lease(self.ctx, "dc-a-0001", "2h"))
        self.assertEqual(code, 1)
        self.assertIn("did not come back", message)
        self.assertGreaterEqual(self.clock() - start, 10 * 60)


class DownTest(OpsBase):
    def setUp(self):
        super().setUp()
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR), sid="501")

    def test_unpushed_work_is_exit_5_naming_the_repository(self):
        self.remote.on("devcloud unpushed", code=5, out="repo\t1 unpushed commit\n")
        code, message = self.fails(lambda: ops.down(self.ctx, "dc-a-0001", force=False))
        self.assertEqual(code, 5)
        self.assertEqual(message, "dc-a-0001 has unpushed work in repo: push it, or pass --force")
        self.assertIn("dc-a-0001", self.servers())
        self.assertEqual(self.remote.commands("devcloud depart"), [])

    def test_force_skips_the_guard_and_the_hold(self):
        self.remote.on("devcloud unpushed", code=5, out="repo\tdirty\n")
        self.remote.on("devcloud depart", code=0)
        self.assertEqual(ops.down(self.ctx, "dc-a-0001", force=True), 0)
        self.assertEqual(self.remote.commands("devcloud unpushed"), [])
        self.assertIn("--force --no-hold", self.remote.commands("devcloud depart")[0])
        self.assertNotIn("dc-a-0001", self.servers())

    def test_a_drop_after_the_ready_line_deletes(self):
        self.remote.on("devcloud depart", code=255, out=READY + "\n", marker=True)
        self.assertEqual(ops.down(self.ctx, "dc-a-0001", force=False), 0)
        depart = self.remote.commands("devcloud depart")[0]
        self.assertIn("--no-poweroff", depart)
        self.assertIn("--force", depart)
        self.assertNotIn("--no-hold", depart)
        self.assertNotIn("dc-a-0001", self.servers())
        self.assertEqual(self.remote.forgotten, ["devcloud-main-501"])

    def test_a_drop_before_it_keeps_the_vm_and_exits_1(self):
        self.remote.on("devcloud depart", code=255, marker=False)
        code, message = self.fails(lambda: ops.down(self.ctx, "dc-a-0001", force=False))
        self.assertEqual(code, 1)
        self.assertIn("unknown", message)
        self.assertIn("dc-a-0001", self.servers())

    def test_a_held_departure_exits_1_naming_the_hold_and_force(self):
        self.remote.on("devcloud depart", code=4)
        code, message = self.fails(lambda: ops.down(self.ctx, "dc-a-0001", force=False))
        self.assertEqual(code, 1)
        self.assertIn("held", message)
        self.assertIn("--force", message)
        self.assertIn("dc-a-0001", self.servers())

    def test_unreachable_asks_for_force_which_deletes_straight_away(self):
        self.remote.on("true", code=255)
        code, message = self.fails(lambda: ops.down(self.ctx, "dc-a-0001", force=False))
        self.assertEqual(code, 1)
        self.assertIn("--force", message)
        self.assertIn("dc-a-0001", self.servers())
        self.assertEqual(ops.down(self.ctx, "dc-a-0001", force=True), 0)
        self.assertNotIn("dc-a-0001", self.servers())
        self.assertEqual(self.remote.commands("devcloud depart"), [])

    def test_an_enrolled_vm_deleted_without_a_confirmed_leave_is_named_for_the_desk(self):
        # The desk revokes nothing for being offline (H4): the owner drops it with the admin command.
        self.add_server("dc-k-0001", vm_labels(expires=NOW + HOUR, **{"devcloud-enroll": "key"}), sid="502")
        self.add_server("dc-k-0002", vm_labels(expires=NOW + HOUR, **{"devcloud-enroll": "key"}), sid="503")
        self.remote.on("true", code=255, target="dc-k-0001")
        self.assertEqual(ops.down(self.ctx, "dc-k-0001", force=True), 0)
        self.assertIn("dc-k-0001: deleted without its departure (unreachable); it was enrolled at the desk by a "
                      "provisioning key and neither its departure nor the desk confirmed its leave, so it may still "
                      "be in the desk's Machines; if so, run `zsh apps/desk-hub/deploy/production-run.sh admin machine drop dc-k-0001` (the owner, in a MAWS "
                      "worktree)", self.out.getvalue())
        self.remote.on("devcloud depart", code=255, marker=True, target="dc-k-0002",
                       out="devcloud depart: leave: ok — left the desk\n" + READY + "\n")
        self.assertEqual(ops.down(self.ctx, "dc-k-0002", force=False), 0)
        self.assertIn("dc-k-0002: departed and deleted\n", self.out.getvalue())

    def test_the_delete_rechecks_the_label(self):
        self.remote.on("devcloud depart", code=0)
        self.behave(drop_on_get="devcloud")
        code, _ = self.fails(lambda: ops.down(self.ctx, "dc-a-0001", force=False))
        self.assertEqual(code, 1)
        self.assertIn("dc-a-0001", self.servers())


class LabelLockTest(OpsBase):
    """A merge of labels is a read and a whole replacement: a `vm lease` and
    a `vm owner` of one host, side by side on this Mac, each wait for the
    other's merge, so neither writes back what it read before the other."""

    def setUp(self):
        super().setUp()
        self.add_server("dc-a-0001", vm_labels(expires=NOW + HOUR, **{"devcloud-creator": "abcd1234"}))
        self.remote.on("devcloud lease set", out=f"{NOW + 2 * HOUR}\n")
        self.threads["builder"] = thread_answer()
        held = {"tag": "@abcd1234", "project": "example", "takes_project": True}

        def write(target, command):
            words = command.split()
            held.update(tag=words[4].strip("'"), project=words[5].strip("'"))
            return Result(0, json.dumps(held) + "\n", "", False)
        self.remote.on("python3 -P - write", fn=write)
        self.remote.on("python3 -P - read", fn=lambda target, command: Result(0, json.dumps(held) + "\n", "", False))
        self.gate = self.tmp / "gate"

    def ctx_waiting(self):
        """A second command's context, which says when it asks for the host's lock."""
        ctx = self.make_ctx(out=io.StringIO(), err=io.StringIO())
        asked = threading.Event()
        real = ctx.host_lock

        def host_lock(name):
            asked.set()
            return real(name)
        ctx.host_lock = host_lock
        return ctx, asked

    def side_by_side(self, first, second):
        """`first` held at the provider's `get` inside its merge, `second` run
        until it asks for the lock; then the gate opened. Each returns 0."""
        self.behave(gate={"get": str(self.gate)})
        results, threads = {}, []
        try:
            one = threading.Thread(target=lambda: results.update(first=first(self.ctx)))
            threads.append(one)
            one.start()
            deadline = time.monotonic() + 30
            while not pathlib.Path(str(self.gate) + ".waiting").exists():
                self.assertLess(time.monotonic(), deadline, "the first never reached its merge")
                time.sleep(0.02)
            gets = self.ops().count("get")
            ctx, asked = self.ctx_waiting()
            two = threading.Thread(target=lambda: results.update(second=second(ctx)))
            threads.append(two)
            two.start()
            self.assertTrue(asked.wait(30), "the second never reached its merge")
            time.sleep(0.3)
            self.assertNotIn("second", results, "the second waits for the first's merge")
            self.assertEqual(self.ops().count("get"), gets, "the second's merge has not reached the provider")
        finally:
            self.gate.write_text("")
            for each in threads:
                each.join(30)
        self.assertEqual(results, {"first": 0, "second": 0})
        labels = self.servers()["dc-a-0001"]["labels"]
        self.assertEqual((labels["devcloud-expires"], labels["devcloud-creator"]),
                         (str(NOW + 2 * HOUR), SESSION[:8]), "the new lease and the new owner")

    def test_a_handover_waits_for_a_lease_held_inside_its_merge(self):
        self.side_by_side(lambda ctx: ops.lease(ctx, "dc-a-0001", "2h"),
                          lambda ctx: owner.run(ctx, "dc-a-0001", "builder"))

    def test_a_lease_waits_for_a_handover_held_inside_its_merge(self):
        self.side_by_side(lambda ctx: owner.run(ctx, "dc-a-0001", "builder"),
                          lambda ctx: ops.lease(ctx, "dc-a-0001", "2h"))

    def test_the_reaper_and_the_image_builder_merge_under_the_lock(self):
        taken = []
        real = self.ctx.host_lock

        def host_lock(name):
            taken.append(name)
            return real(name)
        self.ctx.host_lock = host_lock
        self.add_server("dc-bake-0002", {"devcloud": "builder"}, created=NOW - 60)
        builder = next(e for e in self.ctx.fleet(kinds=None) if e.vm["name"] == "dc-bake-0002")
        images._discard(self.ctx, builder, "setup")
        self.assertIn("dc-bake-0002", taken)
        entry = next(e for e in self.ctx.fleet() if e.vm["name"] == "dc-a-0001")
        action = reaper.Action("label", "held", {"devcloud-held": "1"}, ())
        with mock.patch.object(reaper, "decide", return_value=action):
            reaper._expired(self.ctx, entry, bounded=False)
        self.assertEqual(taken.count("dc-a-0001"), 1)
        self.assertEqual(self.servers()["dc-a-0001"]["labels"]["devcloud-held"], "1")

    def test_no_merge_of_labels_is_left_outside_merge_labels(self):
        """Every call of set_labels with merge=True is Context.merge_labels's own."""
        found = []
        for path in sorted((paths.DEVCLOUD / "driver").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "set_labels" and any(
                        k.arg == "merge" for k in node.keywords):
                    found.append((path.name, node.lineno))
        self.assertEqual([name for name, _ in found], ["context.py"], found)
