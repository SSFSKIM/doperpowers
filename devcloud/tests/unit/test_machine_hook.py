"""The SessionStart hook that tells a session about the machine it runs on (hooks/machine.sh), run as Claude Code runs it, on the
machine that the tests are on."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import _path

HOOK = pathlib.Path(_path.DEVCLOUD) / "hooks/machine.sh"
MAC = sys.platform == "darwin"


def started(text, event="SessionStart", kind="hook_success"):
    return json.dumps({"attachment": {"type": kind, "hookName": f"{event}:startup", "hookEvent": event, "content": text}}, separators=(",", ":"))


class MachineHookTest(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="devcloud-hook-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.told, self.transcript = self.dir / "machines.md", self.dir / "session.jsonl"
        ask = ["scutil", "--get", "LocalHostName"] if MAC else ["hostname", "-s"]
        got = subprocess.run(ask, capture_output=True, text=True)
        self.host = got.stdout.strip() or os.uname().nodename.split(".")[0]

    def run_hook(self, **env):
        said = subprocess.run(["/bin/bash", HOOK], input=json.dumps({"transcript_path": str(self.transcript), "source": "resume"}), text=True,
                              capture_output=True, check=True,
                              env={**os.environ, "DEVCLOUD_PROFILE": str(self.dir), "DEVCLOUD_ETC": str(self.dir / "none"), **env})
        self.assertEqual(said.stderr, "")
        return said.stdout

    def test_the_persons_words_come_with_this_machines_section_marked(self):
        self.told.write_text(f"All * of them.\n\n## other (Other-1): `ssh o`\nIts files.\n\n## here, ({self.host}): `ssh h`\nLast line")
        said = self.run_hook()
        self.assertIn("this session runs on here, " + ("macOS" if MAC else "Linux"), said)
        self.assertTrue(said.endswith(f"\nAll * of them.\n\n## other (Other-1): `ssh o`\nIts files.\n\n## here, ({self.host}): `ssh h` "
                                      "(this machine)\nLast line\n"), said)
        self.assertEqual("Not on it: Metal" in said, not MAC)

    def test_a_pattern_names_many_hosts_and_each_keeps_its_name(self):
        self.told.write_text(f"## cloud hosts ({self.host[:2]}*)\nShared.\n")
        (self.dir / "etc").mkdir()
        said = self.run_hook(DEVCLOUD_ETC=str(self.dir / "etc"))
        self.assertIn(f"this session runs on {self.host}, a cloud host, ", said)
        self.assertIn(f"({self.host[:2]}*) (this machine)\n", said)

    def test_a_session_that_ran_elsewhere_hears_where(self):
        self.told.write_text(f"## here ({self.host})\n")
        moved = "Until now it ran on desk: "
        self.transcript.write_text(started("devcloud: this session runs on desk, macOS arm64") + "\n")
        self.assertIn(moved, self.run_hook())
        with self.transcript.open("a") as f:        # the same words in what the session read or wrote are not a start's
            f.write(json.dumps({"text": started("devcloud: this session runs on third, Linux")}) + "\n")
            f.write(started("devcloud: this session runs on third, Linux", event="PreToolUse") + "\n")
        self.assertIn(moved, self.run_hook())
        with self.transcript.open("a") as f:
            f.write(started(self.run_hook()) + "\n")
        self.assertNotIn("Until now", self.run_hook())

    def test_without_the_persons_words_only_a_linux_machine_says_something(self):
        said = self.run_hook()
        self.assertEqual(said == "", MAC)
        self.assertEqual(self.run_hook(SMNS_INTERNAL="1"), "")


if __name__ == "__main__":
    unittest.main()
