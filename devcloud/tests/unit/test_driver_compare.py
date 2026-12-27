"""`devcloud vm compare` and the lines `up` ends with: what counts as a
difference, what the profile explains, and the probe against a stand-in
`claude`."""
import json
import os
import pathlib
import stat
import subprocess
import sys
from unittest import mock

import _path  # noqa: F401
from driver import compare
from driver.errors import DriverError

from driver_fixtures import DriverBase, status_json
from test_driver_up import opts
from driver import up

INIT = {"type": "system", "subtype": "init", "claude_code_version": "9", "model": "m", "permissionMode": "auto",
        "tools": ["Bash", "mcp__x__go"], "skills": ["s"], "slash_commands": ["s", "c"], "agents": ["a"],
        "plugins": [{"name": "p", "version": "1"}],
        "mcp_servers": [{"name": "x", "status": "failed"}, {"name": "y", "status": "pending"}]}


def said(problems=(), **facts):
    return {"facts": facts, "problems": list(problems)}


class JudgeTest(DriverBase):
    def judge(self, mac, host, toml=""):
        (self.profile_dir / "compare.toml").write_text(toml)
        return compare.judge(mac, host, compare.read(self.profile_dir))

    def test_each_kind_of_difference(self):
        v = self.judge(said(**{"tool a": "", "model": "m", "server x": "", "plugin p": "1", "setting env.K": "#1"}),
                       said(["broken"], **{"tool b": "", "model": "n", "server x": "failed", "plugin p": "2",
                                           "setting env.K": "#2"}))
        self.assertEqual(v.wrong, ("on the host: broken", "model: m here, n on the host",
                                   "server x: ok here, failed on the host", "setting env.K: another value on the host",
                                   "tool a: only on this Mac", "tool b: only on the host"))
        self.assertEqual(v.newer, ("p (1 here, 2 there)",))

    def test_what_the_profile_explains_is_not_wrong(self):
        v = self.judge(said(**{"tool mcp__x__a": "", "tool mcp__x__b": "", "tool c": ""}), said(),
                       '[[expected]]\nmatch = ["tool mcp__x__*"]\nwhy = "needs a screen"\n')
        self.assertEqual(v.wrong, ("tool c: only on this Mac",))
        self.assertEqual(v.meant, (("needs a screen", ("tool mcp__x__a", "tool mcp__x__b")),))

    def test_a_profile_that_does_not_parse_is_named(self):
        for toml in ("programs = [1]", "colour = 1", '[[expected]]\nmatch = "x"', "="):
            with self.assertRaises(DriverError) as caught:
                self.judge(said(), said(), toml)
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("compare.toml", str(caught.exception))


class ProbeTest(DriverBase):
    def test_the_probe_reads_a_session_and_prints_no_value_of_the_environment(self):
        home = self.profile_dir.parent / "probe-home"
        (home / ".claude").mkdir(parents=True)
        (home / "bin").mkdir()
        (home / ".claude/settings.json").write_text(json.dumps(
            {"env": {"PLAIN": "a-value"}, "apiKey": "b-value", "prependPlugins": ["z", "a"], "theme": "dark", "enabledPlugins": {"p@m": True}}))
        (home / ".claude.json").write_text(json.dumps({"someApiKey": "c-value", "table": {"token": "d-value"}, "on": True}))
        (home / ".claude/CLAUDE.md").write_text("rules")
        claude = home / "bin/claude"
        claude.write_text(f"#!/bin/sh\necho 'not json'\necho '{json.dumps(INIT)}'\nexec sleep 60\n")
        claude.chmod(claude.stat().st_mode | stat.S_IXUSR)
        asked = {"programs": ["claude", "no-such-program"], "preferences": ["copyOnSelect", "someApiKey", "table", "on"], "check": "echo wrong"}
        done = subprocess.run([sys.executable, str(compare.PROBE), json.dumps(asked)], capture_output=True, text=True,
                              timeout=60, env={"HOME": str(home), "PATH": f"{home}/bin:{os.environ['PATH']}"})
        said = compare.parsed(done.stdout, "here")
        facts = said["facts"]
        self.assertEqual(said["problems"], ["no-such-program is not on a session's PATH", "wrong"])
        for name, value in {"Claude Code": "9", "tool mcp__x__go": "", "skill s": "", "command c": "", "plugin p": "1",
                            "server x": "failed", "server y": "", "setting theme": "dark",
                            "setting prependPlugins": '["z", "a"]', "preference on": True,
                            "preference copyOnSelect": None}.items():
            self.assertEqual(facts[name], value, name)
        self.assertNotIn("command s", facts, "a skill is not listed twice")
        self.assertIn("file CLAUDE.md", facts)
        self.assertNotIn("-value", done.stdout)


    def test_managed_settings_over_the_persons(self):
        from driver import setup_probe
        self.assertEqual(setup_probe.merged({"prependPlugins": ["a"], "deny": ["x"], "t": {"a": 1, "b": 1}},
                                            {"prependPlugins": [], "deny": ["y"], "t": {"b": 2}}),
                         {"prependPlugins": [], "deny": ["x", "y"], "t": {"a": 1, "b": 2}})


class DepartureTest(DriverBase):
    def test_no_session_is_started_on_a_host_that_leaves(self):
        host = type("Host", (), {"name": "dc-a-0001", "alias": "x"})
        with mock.patch.object(compare.hostctl, "lifecycle", lambda ctx, host: "held"), \
                self.assertRaises(DriverError) as caught:
            compare.there(self.ctx, host)
        self.assertIn("departure has started", str(caught.exception))
        self.assertEqual(self.remote.calls, [])


class UpEndsWithItTest(DriverBase):
    def up(self, host_says, **kw):
        self.remote.on("status.json", out=status_json() + "\nactive")
        self.remote.on("cloud-init status", out="status: done\n")
        self.remote.on("python3 - ", out=host_says)
        self.hexes = getattr(self, "hexes", iter(["7f3a", "7f3b"]))
        ctx = self.make_ctx(token_hex=lambda: next(self.hexes), **kw)
        self.assertEqual(up.run(ctx, opts()), 0)
        return self.out.getvalue().rsplit("ready in", 1)[1]

    def test_the_differences_follow_the_ready_line(self):
        out = self.up("SETUP " + json.dumps(said(**{"model": "other"})))
        self.assertIn("setup     1 difference", out)
        self.assertIn("model: m here, other on the host", out)

    def test_the_same(self):
        self.assertIn("loads what one on this Mac does", self.up("SETUP " + json.dumps(said(model="m"))))

    def test_a_comparison_that_fails_never_fails_up(self):
        self.assertIn("setup     not compared with this Mac's: no answer from dc-", self.up("ssh: lost"))

        def broken():
            raise OSError("no claude")
        self.assertIn("not compared with this Mac's: no claude", self.up("", setup_here=broken))
