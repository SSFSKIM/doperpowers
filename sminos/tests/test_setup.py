"""Drive both launchers and daemon install, never a real service manager or account."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
from pathlib import Path
import plistlib
import pty
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest


PLUGIN = Path(__file__).resolve().parents[1]
CLI = PLUGIN / "bin/sminos"
SCRIPTS = PLUGIN / "skills/sminos/scripts"
HOOKS = "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"
ORDER = ["to-human@doperpowers", "sminos@doperpowers", "doperpowers@doperpowers"]
SECRET = "private-do-not-display"

# A fresh manager, whose loaded state outlives a call. Even an error can contain secrets.
MANAGER = r"""#!/bin/sh
echo private-do-not-display >&2
cd "$HOME" || exit 1
case "$*" in
  print*) if test -f stale; then printf '  arguments = {\n    /gone/python\n    /old/sminos.py\n    daemon\n    run\n  }\n'; fi
          if test -f oldhome; then printf '  environment = {\n    SMINOS_HOME => /old/home\n  }\n'; fi
          test -f running; exit ;;
  *is-active*) test -f running; exit ;;
  *NeedDaemonReload*) if test -f stale; then echo yes; else echo no; fi; exit ;;
  *is-enabled*) test -f enabled && echo enabled; exit ;;
  *show-user*) if test -f linger; then echo yes; else echo no; fi; exit ;;
esac
echo "$*" >> changes
case "$*" in
  *enable-linger*) test ! -f denied || exit 1; : > linger ;;
  *daemon-reload*) test ! -f interrupted || exit 1; /bin/rm -f stale ;;
  *enable\ --now*) test ! -f activation-fails || exit 1; : > enabled; : > running ;;
  *" stop "*) /bin/rm -f running ;;
  bootout*) /bin/rm -f running throttled; : > busy ;;
  bootstrap*) if test -f busy; then /bin/rm busy; exit 5; fi; : > running ;;
  kickstart*) test ! -f throttled || exit 1; : > running ;;
  *restart*) : > running ;;
  *) exit 1 ;;
esac
"""


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name).resolve()
        self.config = h / "config dir"
        self.config.mkdir()
        self.settings = self.config / "settings.json"
        self.plist = h / "Library/LaunchAgents/com.doperpowers.sminos-daemon.plist"
        self.unit = h / ".config/systemd/user/sminos-daemon.service"
        self.bin = b = h / "bin"
        b.mkdir()
        for name in ("launchctl", "systemctl", "loginctl"):
            (b / name).write_text(MANAGER)
            (b / name).chmod(0o700)
        # A clean Mac uses Apple's Bash 3.2, not a newer one from Homebrew.
        (b / "bash").symlink_to("/bin/bash")
        for name in ("dirname", "readlink"):
            (b / name).symlink_to(shutil.which(name))
        (b / "python3").symlink_to(sys.executable)
        self.policy = h / "managed-settings.json"
        (h / "sitecustomize.py").write_text(
            "import os, sys, sminos_move_machine as m\nm.MANAGED[sys.platform] = os.environ['HOME']\n")
        self.env = dict(HOME=str(h), SMINOS_HOME=str(h / "state"), PATH=str(b), SMINOS_SERVICE="systemd",
                        CLAUDE_CONFIG_DIR=str(self.config), PYTHONPATH=f"{h}:{SCRIPTS}", PYTHONDONTWRITEBYTECODE="1")
        self.changes = h / "changes"

    def call(self, *args, answer=None, ok=True, cli=CLI):
        master, slave = pty.openpty()
        try:
            if answer is not None:
                os.write(master, answer.encode() + b"\n")
            p = subprocess.run([cli, *args], text=True, env=self.env, timeout=20,
                               stdin=slave if answer is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        finally:
            os.close(master)
            os.close(slave)
        self.assertNotIn(SECRET, p.stdout)
        self.assertNotIn("Traceback", p.stdout)
        self.assertEqual(p.returncode == 0, ok, p.stdout)
        return p.stdout

    def responder(self):
        # The manager being up is not enough. Only answer the CLI socket after it starts.
        d = self.home / "state/daemon"
        d.mkdir(parents=True)
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(str(d / "cli.sock"))
        sock.listen()
        sock.settimeout(0.1)
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                try:
                    conn, _ = sock.accept()
                except TimeoutError:
                    continue
                with conn:
                    conn.settimeout(1)
                    if conn.recv(4096) and (self.home / "running").exists() and not (self.home / "throttled").exists():
                        conn.sendall(b'{"t":"refuse","v":1,"why":"protocol 1 only"}\n')

        t = threading.Thread(target=serve)
        t.start()
        self.addCleanup(sock.close)
        self.addCleanup(t.join)
        self.addCleanup(stop.set)

    def test_plan_decline_or_no_terminal_never_migrates_or_changes_files(self):
        out = self.call("setup", ok=False)
        for name in (self.settings, HOOKS, "prependPlugins", self.unit, "linger", "--yes"):
            self.assertIn(str(name), out)
        out = self.call("setup", answer="no", ok=False)
        self.assertIn("installed plugins", out)
        self.assertFalse(self.changes.exists())
        self.assertFalse(any(self.config.iterdir()))
        for path in (self.home / ".claude", self.home / "state", self.unit):
            self.assertFalse(path.exists())

    def test_undo_help_never_migrates(self):
        out = self.call("setup", "--help")
        for word in ("--yes", "bootout", "disable --now", "disable-linger", "settings.json", "sminos-python"):
            self.assertIn(word, out)
        self.assertFalse((self.home / "state").exists())

    def test_partial_settings_symlink_format_mode_backup_consent_and_repeat(self):
        self.responder()
        actual = self.home / "dotfiles.json"
        kept = '\t"else" : { "x":1.00, "secret" : "' + SECRET + '" },\r\n'
        before = ('{\r\n' + kept + '\t"env": { "Z": "z" },\r\n\t"prependPlugins": '
                  '["cua@cua", "sminos@doperpowers", "other@x"]\r\n}\r\n').encode()
        actual.write_bytes(before)
        actual.chmod(0o640)
        self.settings.symlink_to(actual)
        out = self.call("setup", answer="yes")
        self.assertIn(str(actual), out)
        self.assertTrue(self.settings.is_symlink())
        after = actual.read_bytes()
        self.assertIn(kept.encode(), after)
        self.assertEqual(actual.stat().st_mode & 0o777, 0o640)
        self.assertEqual(json.loads(after)["env"], {"Z": "z", HOOKS: "1"})
        self.assertEqual(json.loads(after)["prependPlugins"], ORDER + ["cua@cua", "other@x"])
        copies = [p for p in self.config.iterdir() if p.read_bytes() == before]
        self.assertEqual(len(copies), 1)
        self.assertIn(str(copies[0]), out)
        self.assertEqual(copies[0].stat().st_mode & 0o077, 0)
        self.assertIn("daemon-reload", self.changes.read_text())
        self.assertIn("enable --now sminos-daemon.service", self.changes.read_text())
        self.assertTrue((self.home / "linger").is_file())
        self.assertIn("daemon", out.splitlines()[-1])
        stamps = {p: p.stat().st_mtime_ns for p in (*self.config.iterdir(), self.unit, self.changes)}
        self.assertIn("nothing to do", self.call("setup").lower())
        self.assertEqual(stamps, {p: p.stat().st_mtime_ns for p in stamps})

    def test_bad_json_or_keys_and_explicit_opt_out_never_overridden(self):
        for bad in ('{"token":"' + SECRET, '{"env":[]}', '{"prependPlugins":{}}', '{"env":{},"env":{}}',
                    json.dumps({"env": {HOOKS: SECRET}})):
            self.settings.write_text(bad)
            self.assertIn(str(self.settings), self.call("setup", "--yes", ok=False))
            self.assertEqual(self.settings.read_text(), bad)
        self.settings.unlink()
        self.env[HOOKS] = SECRET
        self.assertIn(HOOKS, self.call("setup", "--yes", ok=False))
        self.assertFalse(self.changes.exists())
        self.assertFalse(any(self.config.iterdir()))

    def test_policy_owns_order_even_if_absent_and_can_supply_hooks(self):
        self.policy.write_text(json.dumps({"env": {HOOKS: "1"}}))
        self.assertIn("prependPlugins", self.call("setup", "--yes", ok=False))
        self.assertFalse(self.changes.exists())
        more = self.home / "managed-settings.d"
        more.mkdir()
        (more / "plugins.json").write_text(json.dumps({"prependPlugins": ORDER}))
        self.responder()
        out = self.call("setup", "--yes")
        self.assertIn("managed", out.lower())
        self.assertIn(HOOKS, out)
        self.assertIn("prependPlugins", out)
        self.assertFalse(self.settings.exists())

    def test_interrupted_after_unit_write_and_linger_denied(self):
        self.responder()
        (self.home / "interrupted").touch()
        self.assertIn("daemon-reload", self.call("setup", "--yes", ok=False))
        self.assertTrue(self.unit.exists())
        (self.home / "interrupted").unlink()
        (self.home / "denied").touch()
        out = self.call("setup", "--yes")
        self.assertIn("loginctl enable-linger", out)
        self.assertTrue((self.home / "running").exists())
        self.assertFalse((self.home / "linger").exists())
        self.assertIn("running", out.splitlines()[-1])

    def test_launchd_loaded_reinstall_retries_error_five_and_pins_both_launchers(self):
        self.env.update(SMINOS_SERVICE="launchd")
        self.responder()
        self.plist.parent.mkdir(parents=True)
        self.plist.write_text("<?xml version='1.0'?><plist><dict>")
        self.plist.chmod(0o600)
        (self.home / "running").touch()
        (self.bin / "python3").unlink()
        (self.bin / "python3").write_text("#!/bin/sh\nexit 1\n")
        (self.bin / "python3").chmod(0o700)
        python = self.bin / "python3.12"
        python.symlink_to(sys.executable)
        out = self.call("setup", "--yes")
        self.assertIn(str(self.plist), out)
        self.assertIn(str(python), out)
        self.assertIn("bootout", self.changes.read_text())
        self.assertEqual(self.changes.read_text().count("bootstrap"), 2)
        self.assertEqual(plistlib.loads(self.plist.read_bytes())["ProgramArguments"][0], str(python))
        for cli in (CLI, SCRIPTS / "sminos"):
            self.assertIn("sminos", self.call("help", cli=cli))
        self.assertIn("nothing to do", self.call("setup").lower())

    def test_service_repair_keeps_its_existing_environment(self):
        self.responder()
        route = self.home / "gateway.json"
        route.write_text(json.dumps({"env": {"ROUTE": ""}}))
        self.env.update(CLODEX_SETTINGS=str(route), ROUTE=SECRET + ' "/$xyz%\\\n')
        self.call("setup", "--yes")
        before = [line for line in self.unit.read_bytes().splitlines() if line.startswith(b"Environment=")]
        self.assertIn(SECRET.encode(), b"".join(before))
        self.unit.write_bytes(self.unit.read_bytes().replace(b"ExecStart=", b"ExecStart=/gone/python "))
        del self.env["ROUTE"]
        self.call("setup", "--yes")
        self.assertNotIn("/gone/python", self.unit.read_text())
        self.assertEqual(before, [line for line in self.unit.read_bytes().splitlines() if line.startswith(b"Environment=")])
        self.env.update(SMINOS_SERVICE="launchd", DAEMON_HOST="old-machine")
        self.call("setup", "--yes")
        del self.env["DAEMON_HOST"]
        old = plistlib.loads(self.plist.read_bytes())
        old["ProgramArguments"][1] = "/gone/sminos.py"
        self.plist.write_bytes(plistlib.dumps(old))
        self.call("setup", "--yes")
        self.assertEqual(plistlib.loads(self.plist.read_bytes())["EnvironmentVariables"], old["EnvironmentVariables"])

    def test_systemd_file_updated_but_still_running_previous_service(self):
        self.responder()
        self.call("setup", "--yes")
        (self.home / "stale").touch()
        self.changes.unlink()
        fail = self.home / "activation-fails"
        fail.touch()
        self.call("setup", "--yes", ok=False)
        self.assertFalse((self.home / "stale").exists(), "the unit has been reloaded")
        self.assertFalse((self.home / "running").exists(), "the old daemon must not mask the interruption")
        fail.unlink()
        self.call("setup", "--yes")
        self.assertTrue((self.home / "running").exists())
        self.assertIn("daemon-reload", self.changes.read_text())

    def test_launchd_file_updated_but_still_running_previous_service(self):
        self.env.update(SMINOS_SERVICE="launchd")
        self.responder()
        self.call("setup", "--yes")
        (self.home / "stale").touch()
        self.changes.unlink()
        self.call("setup", "--yes")
        self.assertTrue(self.changes.exists(), "the manager still uses the old definition")
        self.assertIn("bootout", self.changes.read_text())
        self.assertIn("bootstrap", self.changes.read_text())

    def test_loaded_but_unresponsive_launch_agent_recovers_without_waiting_for_the_throttle(self):
        self.env.update(SMINOS_SERVICE="launchd")
        self.responder()
        self.call("setup", "--yes")
        (self.home / "throttled").touch()
        self.call("setup", "--yes")
        self.assertFalse((self.home / "throttled").exists())
        self.assertIn("nothing to do", self.call("setup").lower())

    def test_launchd_running_previous_environment(self):
        self.env.update(SMINOS_SERVICE="launchd")
        self.responder()
        self.call("setup", "--yes")
        (self.home / "oldhome").touch()
        self.changes.unlink()
        self.call("setup", "--yes")
        self.assertTrue(self.changes.exists(), "the loaded job still has the wrong home")
        self.assertIn("bootout", self.changes.read_text())
        self.assertIn("bootstrap", self.changes.read_text())

    def test_log_directory_missing_after_restoring_a_service_file(self):
        self.call("daemon", "install")
        state = self.home / "state"
        state.rename(self.home / "saved")
        (self.home / "interrupted").touch()
        self.assertIn("daemon-reload", self.call("setup", "--yes", ok=False))
        self.assertTrue(state.is_dir())
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)

    def test_no_python_explains_install_without_changing_anything(self):
        (self.bin / "python3").unlink()
        out = self.call("setup", "--yes", ok=False)
        self.assertIn("3.10", out)
        self.assertIn("install", out)
        self.assertFalse(self.changes.exists())


if __name__ == "__main__":
    unittest.main()
